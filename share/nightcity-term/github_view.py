"""GitHub view for the Night City TERMINAL: your year the way GitHub draws it, then a live console.

Toggled by GIT in the terminal header (saved as "github" in ~/.config/nightcity/term.json). It
replaces the animation the way THEME does, and every other control keeps working.

  stats     contributions over 12 months, streak, today (a moon phase against your average active
            day), this week day by day, open PRs. One grid from the header's red bar to its rule.
  grid      the contribution calendar: 7 rows (Sunday..Saturday) by 53 weeks, GitHub's five levels
            in the theme's accent. Each square takes the preset's corner (square, round, cut); Clair
            Obscur lays gilt lozenges. Above each week stands its building (the week total, lit
            windows, a beacon on this week); to the right, the average per weekday. The current
            streak glows as embers and a spark hops through them to today, which flares when it
            lands. The best day wears a ring. On opening, the grid arrives as a wave, oldest first.
  feed      pushes (head commit, CI mark, lines added/removed), PRs, issues, branches, in fixed
            columns, typed in as they arrive. Hover a row to read its whole message.
  card      open PRs (checks, review state; hover for the whole title) or the repos with your most
            default-branch commits in 30 days. Click its tabs or scroll over the widget to switch.
Hover a day for its date, count and week; click a day, a week's building, a feed line, a PR or a
repo to open it in the browser. Click SYNC to fetch now.

Data comes from the `gh` CLI and its stored login: one GraphQL query plus the events API, in a
worker thread, every 5 minutes while the view is open. The last good answer is cached in
~/.config/nightcity/github-cache.json (the widget's sandbox can only write there), so the view
opens instantly and keeps working offline.

Everything is painted with the live theme roles the host passes in (`kit`), so the view follows
every preset; the vibe changes shapes and words (Clair Obscur: lozenges, spires, French).
"""
from datetime import date, datetime, timezone
import json
import math
import os
import re
from pathlib import Path
import subprocess
import tempfile
import threading
import time

import cairo
import numpy as np

CACHE = Path.home() / '.config/nightcity/github-cache.json'
REFRESH = 300                     # seconds between syncs while the view is open
RETRY = 60                        # after a failed sync
MONO = 'JetBrainsMono Nerd Font'
SPIN = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'           # glyphs JetBrainsMono really has (no ◐◓◑◒)
TYPE_RATE = 140                   # characters per second while a feed line types in
MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
MOIS = 'JANV FÉVR MARS AVR MAI JUIN JUIL AOÛT SEPT OCT NOV DÉC'.split()

WORDS = {
    'nightcity': {
        'title': 'GITHUB', 'contrib': 'CONTRIBUTIONS · 12 MO', 'streak': 'STREAK · BEST %dd',
        'week': 'THIS WEEK', 'active': 'ACTIVE DAYS · OF %d', 'prs': 'OPEN PRs', 'today': 'TODAY',
        'feed': 'LIVE FEED', 'tab_prs': 'PULL REQUESTS', 'tab_repos': 'HOT REPOS · 30D', 'sync': 'SYNC',
        'dialing': 'DIALING GITHUB', 'offline': 'GITHUB UNREACHABLE', 'none': 'no open pull requests',
        'quiet': 'no recent activity', 'week_of': 'WEEK OF %s', 'contribs': '%d contributions',
        'days': 'SMTWTFS', 'avg': 'avg %.0f / day',
        'verbs': {'push': 'PUSH', 'merged': 'MERGE', 'opened': 'OPEN', 'closed': 'CLOSE',
                  'reopened': 'REOPEN', 'issue': 'ISSUE', 'branch': 'BRANCH', 'tag': 'TAG',
                  'repo': 'NEW', 'delete': 'DROP', 'release': 'SHIP', 'star': 'STAR', 'fork': 'FORK',
                  'review': 'REVIEW', 'comment': 'TALK'},
    },
    'clair-obscur': {
        'title': 'LE REGISTRE', 'contrib': 'ŒUVRES · DOUZE MOIS', 'streak': 'SÉRIE · RECORD %dj',
        'week': 'CETTE SEMAINE', 'active': 'JOURS ACTIFS · SUR %d', 'prs': 'REQUÊTES', 'today': 'CE JOUR',
        'feed': 'CHRONIQUE', 'tab_prs': 'REQUÊTES OUVERTES', 'tab_repos': 'ATELIERS · 30J', 'sync': 'SYNC',
        'dialing': "L'ORCHESTRE S'ACCORDE", 'offline': 'SILENCE', 'none': 'aucune requête ouverte',
        'quiet': 'rien de neuf', 'week_of': 'SEMAINE DU %s', 'contribs': '%d œuvres',
        'days': 'DLMMJVS', 'avg': 'moy. %.0f / jour',
        'verbs': {'push': 'PUSH', 'merged': 'FUSION', 'opened': 'OUVRE', 'closed': 'CLOS',
                  'reopened': 'ROUVRE', 'issue': 'TICKET', 'branch': 'BRANCHE', 'tag': 'TAG',
                  'repo': 'NOUVEAU', 'delete': 'EFFACE', 'release': 'SORTIE', 'star': 'ÉTOILE',
                  'fork': 'FORK', 'review': 'REVUE', 'comment': 'MOT'},
    },
}

QUERY = '''query {
  viewer {
    id login name
    contributionsCollection {
      totalCommitContributions restrictedContributionsCount
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
      commitContributionsByRepository(maxRepositories: 8) {
        repository { nameWithOwner url isPrivate primaryLanguage { name } }
        contributions { totalCount }
      }
    }
    repositories(first: 16, ownerAffiliations: [OWNER, ORGANIZATION_MEMBER, COLLABORATOR],
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes { nameWithOwner url isPrivate primaryLanguage { name } }
    }
    pullRequests(states: OPEN, first: 8, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes {
        title number url isDraft reviewDecision repository { nameWithOwner }
        commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
      }
    }
  }
  rateLimit { remaining limit }
}'''


# ---------------------------------------------------------------- data
class GhError(Exception):
    pass


def gh(args, timeout=40):
    env = dict(os.environ, GH_NO_UPDATE_NOTIFIER='1', GH_PROMPT_DISABLED='1', NO_COLOR='1')
    try:
        r = subprocess.run(['gh', *args], capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        raise GhError('the gh CLI is not installed')
    except subprocess.TimeoutExpired:
        raise GhError('github did not answer in %ds' % timeout)
    out = r.stdout.strip()
    if not out:                # GraphQL can answer with data *and* errors: anything printed is usable
        raise GhError((r.stderr.strip().splitlines() or ['gh exited %d' % r.returncode])[-1][:160])
    return json.loads(out)


def graphql(query):
    got = gh(['api', 'graphql', '-f', 'query=' + query])
    return (got or {}).get('data') or {}


def resolve(events):
    """Head commits of pushes and titles of PRs: the events API no longer carries either."""
    want, parts = {}, []
    for ev in events:
        owner, _, name = ev['repo']['name'].partition('/')
        p = ev.get('payload') or {}
        if ev['type'] == 'PushEvent' and p.get('head'):
            key = 'c%d' % len(want)
            want[(ev['repo']['name'], p['head'])] = key
            parts.append('%s: repository(owner: %s, name: %s) { object(oid: %s) { ... on Commit {'
                         ' messageHeadline abbreviatedOid url additions deletions'
                         ' statusCheckRollup { state } } } }'
                         % (key, json.dumps(owner), json.dumps(name), json.dumps(p['head'])))
        elif ev['type'] == 'PullRequestEvent' and p.get('number'):
            k = (ev['repo']['name'], '#%d' % p['number'])
            if k in want:
                continue
            key = 'p%d' % len(want)
            want[k] = key
            parts.append('%s: repository(owner: %s, name: %s) { pullRequest(number: %d) { title url } }'
                         % (key, json.dumps(owner), json.dumps(name), p['number']))
        if len(parts) >= 24:
            break
    if not parts:
        return {}
    try:
        data = graphql('query {\n' + '\n'.join(parts) + '\n}')
    except GhError:
        return {}
    return {k: data.get(v) for k, v in want.items()}


def feed(events, login):
    lookup = resolve(events)
    items = []
    for ev in events:
        typ, repo, p = ev['type'], ev['repo']['name'], ev.get('payload') or {}
        item = {'id': ev['id'], 'when': ev['created_at'], 'repo': repo,
                'url': 'https://github.com/' + repo, 'title': '', 'sha': '', 'ci': None, 'kind': None}
        if typ == 'PushEvent':
            ref = (p.get('ref') or '').replace('refs/heads/', '')
            c = ((lookup.get((repo, p.get('head'))) or {}).get('object')) or {}
            title = c.get('messageHeadline') or 'pushed to ' + ref
            merge = re.match(r'Merge pull request #(\d+) from [^/\s]+/(\S+)', title)
            if merge:                                    # GitHub's merge commits say little: keep the gist
                title = 'merge #%s ← %s' % merge.groups()
            item.update(kind='push', ref=ref, title=title,
                        sha=c.get('abbreviatedOid') or (p.get('head') or '')[:7],
                        url=c.get('url') or item['url'] + '/tree/' + ref,
                        ci=(c.get('statusCheckRollup') or {}).get('state'),
                        add=c.get('additions'), rm=c.get('deletions'))
        elif typ == 'PullRequestEvent':
            pr = (lookup.get((repo, '#%d' % p.get('number', 0))) or {}).get('pullRequest') or {}
            action = p.get('action')
            item.update(kind=action if action in ('merged', 'opened', 'closed', 'reopened') else 'opened',
                        sha='#%s' % p.get('number', ''), title=pr.get('title') or 'pull request',
                        url=pr.get('url') or '%s/pull/%s' % (item['url'], p.get('number', '')))
        elif typ == 'IssuesEvent':
            issue = p.get('issue') or {}
            item.update(kind='issue', sha='#%s' % issue.get('number', ''),
                        title='%s · %s' % (p.get('action', ''), issue.get('title', '')),
                        url=issue.get('html_url') or item['url'])
        elif typ == 'CreateEvent':
            kind = {'branch': 'branch', 'tag': 'tag'}.get(p.get('ref_type'), 'repo')
            item.update(kind=kind, title=p.get('ref') or p.get('description') or repo.split('/')[-1])
        elif typ == 'DeleteEvent':
            item.update(kind='delete', title=p.get('ref') or '')
        elif typ == 'ReleaseEvent':
            rel = p.get('release') or {}
            item.update(kind='release', title=rel.get('name') or rel.get('tag_name') or '',
                        url=rel.get('html_url') or item['url'])
        elif typ == 'WatchEvent':
            item.update(kind='star', title='starred ' + repo)
        elif typ == 'ForkEvent':
            item.update(kind='fork', title='forked ' + repo)
        elif typ == 'PullRequestReviewEvent':
            item.update(kind='review', title=(p.get('review') or {}).get('state', '').lower())
        elif typ in ('IssueCommentEvent', 'CommitCommentEvent', 'PullRequestReviewCommentEvent'):
            item.update(kind='comment', title=((p.get('issue') or {}).get('title')) or 'comment',
                        url=(p.get('comment') or {}).get('html_url') or item['url'])
        if item['kind']:
            items.append(item)
    # the PR events come in bursts (opened, synchronized, merged...): keep the latest per PR and action
    seen, out = set(), []
    for it in items:
        key = (it['kind'], it['repo'], it['sha'] if it['kind'] != 'push' else it['id'])
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out[:24]


def hot(viewer_id, candidates):
    """Repos by your commits on their default branch over the last 30 days, org and private ones included.
    Candidates: the repos you pushed to most recently, plus any the feed mentions."""
    since = datetime.fromtimestamp(time.time() - 30 * 86400, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    parts = []
    for i, r in enumerate(candidates[:20]):
        owner, _, name = r['nameWithOwner'].partition('/')
        parts.append('r%d: repository(owner: %s, name: %s) { defaultBranchRef { target { ... on Commit {'
                     ' history(since: %s, author: {id: %s}) { totalCount } } } } }'
                     % (i, json.dumps(owner), json.dumps(name), json.dumps(since), json.dumps(viewer_id)))
    if not parts:
        return None
    try:
        data = graphql('query {\n' + '\n'.join(parts) + '\n}')
    except GhError:
        return None
    out = []
    for i, r in enumerate(candidates[:20]):
        target = (((data.get('r%d' % i) or {}).get('defaultBranchRef') or {}).get('target')) or {}
        n = (target.get('history') or {}).get('totalCount') or 0
        if n:
            out.append({'repo': r['nameWithOwner'], 'url': r['url'], 'private': r.get('isPrivate', True),
                        'lang': (r.get('primaryLanguage') or {}).get('name') or '', 'commits': n})
    return sorted(out, key=lambda r: -r['commits'])


def fetch():
    data = graphql(QUERY)
    viewer = data.get('viewer')
    if not viewer:
        raise GhError('no viewer in the answer: is `gh auth status` happy?')
    events = gh(['api', '/users/%s/events?per_page=60' % viewer['login']]) or []
    cc = viewer['contributionsCollection']
    days = [[d['date'], d['contributionCount']] for w in cc['contributionCalendar']['weeks']
            for d in w['contributionDays']]
    prs = []
    for n in viewer['pullRequests']['nodes'] or []:
        commits = (n.get('commits') or {}).get('nodes') or []
        rollup = ((commits[0].get('commit') or {}).get('statusCheckRollup') or {}) if commits else {}
        prs.append({'title': n['title'], 'number': n['number'], 'url': n['url'], 'draft': n['isDraft'],
                    'review': n.get('reviewDecision'), 'repo': n['repository']['nameWithOwner'],
                    'ci': rollup.get('state')})
    repos = [{'repo': r['repository']['nameWithOwner'], 'url': r['repository']['url'],
              'private': r['repository']['isPrivate'],
              'lang': (r['repository'].get('primaryLanguage') or {}).get('name') or '',
              'commits': r['contributions']['totalCount']}
             for r in cc['commitContributionsByRepository']]
    candidates = list(viewer['repositories']['nodes'] or [])
    known = {r['nameWithOwner'] for r in candidates}
    for ev in events:                                # recent pushes to repos outside that list
        name = ev['repo']['name']
        if ev['type'] == 'PushEvent' and name not in known:
            known.add(name)
            candidates.insert(0, {'nameWithOwner': name, 'url': 'https://github.com/' + name})
    return {'at': time.time(), 'login': viewer['login'], 'name': viewer.get('name') or viewer['login'],
            'total': cc['contributionCalendar']['totalContributions'],
            'commits': cc['totalCommitContributions'] + cc['restrictedContributionsCount'],
            'days': days, 'prs': prs, 'pr_count': viewer['pullRequests']['totalCount'],
            'repos': hot(viewer['id'], candidates) or repos, 'feed': feed(events, viewer['login']),
            'rate': data.get('rateLimit') or {}}


class Data:
    """The last good answer, refreshed in a worker thread; never blocks the drawing."""

    def __init__(self):
        self.d, self.error, self.busy, self.tried = None, None, False, 0.0
        self.on_new = None
        try:
            self.d = json.loads(CACHE.read_text())
        except (OSError, ValueError):
            pass

    def due(self):
        if self.busy:
            return False
        age = time.time() - (self.d or {}).get('at', 0)
        return age > REFRESH and time.time() - self.tried > (RETRY if self.error else 0)

    def refresh(self, wait=False):
        if self.busy:
            return
        self.busy, self.tried = True, time.time()
        if wait:
            self.run()
        else:
            threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            d = fetch()
            old, self.d, self.error = self.d, d, None
            if self.on_new:
                self.on_new(old, d)
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=CACHE.parent, prefix='.github-cache.')
            with os.fdopen(fd, 'w') as f:
                json.dump(d, f)
            os.replace(tmp, CACHE)
        except GhError as e:
            self.error = str(e)
        except Exception as e:                       # a surprise in the answer: keep the old city
            self.error = '%s: %s' % (type(e).__name__, e)
        finally:
            self.busy = False


# ---------------------------------------------------------------- helpers
def ago(stamp, now=None):
    try:
        then = datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp() if isinstance(stamp, str) else stamp
    except ValueError:
        return ''
    s = max(0, (now or time.time()) - then)
    for unit, size in (('d', 86400), ('h', 3600), ('m', 60)):
        if s >= size:
            return '%d%s' % (s // size, unit)
    return 'now'


def short(repo, login):
    """Your repos by name; anyone else's with the owner's initials: Acme-Widget-Works -> AWW/."""
    owner, _, name = repo.partition('/')
    if owner.lower() == (login or '').lower():
        return name
    parts = [p for p in owner.replace('_', '-').split('-') if p]
    return (''.join(p[0] for p in parts).upper() if len(parts) > 1 else owner) + '/' + name


def fit(s, n):
    s = ' '.join(str(s).split())
    return s if len(s) <= n else s[:max(0, n - 1)] + '…'


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def noise(*k):
    """Stable pseudo-random 0..1 from integers (numpy arrays welcome)."""
    v = np.sin(sum(np.asarray(a, dtype=np.float64) * m for a, m in zip(k, (12.9898, 78.233, 37.719, 4.581))))
    return (v * 43758.5453) % 1.0


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


class Stats:
    """What the calendar says, laid out the way GitHub draws it: columns are weeks, rows Sunday..Saturday."""

    def __init__(self, d):
        days = d.get('days') or []
        self.days = days
        self.cells = []                                  # (col, row, date, count)
        col = 0
        for i, (day, c) in enumerate(days):
            row = (date.fromisoformat(day).weekday() + 1) % 7
            if i and row == 0:
                col += 1
            self.cells.append((col, row, day, c))
        self.ncols = col + 1 if days else 0
        self.weeks = [[] for _ in range(self.ncols)]
        for col, row, day, c in self.cells:
            self.weeks[col].append((day, c))
        self.sums = [sum(c for _, c in w) for w in self.weeks]
        self.peak = max(self.sums + [1])
        counts = [c for _, c in days]
        self.today = counts[-1] if counts else 0
        live = counts[:-1] if counts and counts[-1] == 0 else counts      # today is not over yet
        self.streak = 0
        for c in reversed(live):
            if not c:
                break
            self.streak += 1
        end = len(live)
        self.fuse = list(range(end - self.streak, end))                    # cell indices of the streak
        self.best = run = 0
        for c in counts:
            run = run + 1 if c else 0
            self.best = max(self.best, run)
        active = [c for c in counts if c]
        self.active = len(active)
        self.avg = sum(active) / len(active) if active else 0
        self.week = self.sums[-1] if self.sums else 0
        self.top_day = max(range(len(counts)), key=counts.__getitem__) if counts else None
        # GitHub's five levels: nothing, then the quartiles of the days that had something
        q = np.percentile(active, [25, 50, 75]) if active else [1, 2, 3]
        self.levels = [0 if not c else 1 + int(c > q[0]) + int(c > q[1]) + int(c > q[2]) for c in counts]
        rows = [[c for (_, r, _, c) in self.cells if r == k] for k in range(7)]
        self.by_day = [sum(r) / len(r) if r else 0 for r in rows]


# ---------------------------------------------------------------- view
EXTRA = {
    'nightcity': {'today': 'TODAY · AVG %d', 'streak': 'DAY STREAK · BEST %d', 'byday': 'BY WEEKDAY',
                  'daynames': ('SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'), 'less': 'LESS', 'more': 'MORE',
                  'legend': '%d active days  ·  best day %d on %s  ·  embers mark your %d-day streak',
                  'events': '%d events', 'tip_week': 'week of %s · %d',
                  'cols': ('WHEN', 'EVENT', 'REPO', 'REF', 'MESSAGE', 'DIFF')},
    'clair-obscur': {'today': 'CE JOUR · MOY. %d', 'streak': 'JOURS DE SUITE · RECORD %d', 'byday': 'PAR JOUR',
                     'daynames': ('DIM', 'LUN', 'MAR', 'MER', 'JEU', 'VEN', 'SAM'), 'less': 'MOINS', 'more': 'PLUS',
                     'legend': '%d jours actifs  ·  record %d le %s  ·  les braises suivent vos %d jours',
                     'events': '%d actes', 'tip_week': 'semaine du %s · %d',
                     'cols': ('QUAND', 'ACTE', 'ATELIER', 'RÉF', 'MESSAGE', 'DIFF')},
}
ALPHA = (0, .30, .52, .76, 1.0)            # the five levels, as strength of the accent
ROW = 24                                    # table row
HEAD = 20                                   # pane header
FS = 10                                     # table font size


class GitHubView:
    def __init__(self, area, cols, rows, cw, cell):
        self.area, self.cols, self.rows, self.cw, self.cell = area, cols, rows, cw, cell
        self.open = False
        self.opened = time.time()
        self.tab = 'prs'
        self.data = Data()
        self.data.on_new = self.arrived
        self.typing = {}                    # feed id -> time it starts typing
        self.hits = []
        self.stats = self.stats_for = None
        self.cache = self.cache_key = None  # the settled grid, painted once per data and theme

    # ---- state
    def toggle(self, on=None):
        self.open = (not self.open) if on is None else on
        if self.open:
            self.opened = time.time()
            self.typing = {}
            d = self.data.d
            if d:                           # the feed types itself in, top line first
                for i, it in enumerate(d.get('feed', [])):
                    self.typing[it['id']] = self.opened + .9 + i * .07
            if self.data.due() or (d and time.time() - d.get('at', 0) > 60):
                self.data.refresh()

    def rewind(self, t):
        """Pretend the view opened t seconds ago (for --render)."""
        self.opened -= t
        self.typing = {k: v - t for k, v in self.typing.items()}

    def arrived(self, old, new):
        now = time.time()
        known = {it['id'] for it in (old or {}).get('feed', [])}
        fresh = [it for it in new.get('feed', []) if it['id'] not in known]
        for i, it in enumerate(fresh if old else new.get('feed', [])):
            self.typing.setdefault(it['id'], now + i * .12)

    def fps(self):
        return 12

    def poll(self):
        if self.open and self.data.due():
            self.data.refresh()

    def scroll(self, step):
        self.tab = 'repos' if self.tab == 'prs' else 'prs'

    def click(self, name):
        name = name[3:]
        if name.startswith('tab:'):
            self.tab = name[4:]
            return
        if name == 'sync':
            self.data.refresh()
            return
        for key, *_rect, url in self.hits:
            if key == name and url:
                open_url(url)
                return

    def hit(self, x, y):
        for key, bx, by, bw, bh, _url in reversed(self.hits):    # what is drawn last sits on top
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return 'gh:' + key
        return None

    def title(self, vibe):
        w = WORDS.get(vibe, WORDS['nightcity'])
        d = self.data.d
        if not d:
            return w['title'], ''
        when = ago(d['at'])
        state = 'syncing…' if self.data.busy else ('offline · ' if self.data.error else '') + \
            ('synced just now' if when == 'now' else 'synced %s ago' % when)
        return w['title'], '@%s · %s' % (d['login'], state)

    # ---- layout: one box from the header's red bar to the end of its rule, one 4 px rhythm
    def layout(self, s):
        ax, ay, aw, ah = self.area
        L, R = ax + 10, ax + aw - 10
        g = {'L': L, 'R': R, 'stats': ay + 2}
        g['labels'] = 26                                      # MON / WED / FRI gutter
        g['profile'] = 92                                     # by-weekday column on the right
        avail = R - L - g['labels'] - g['profile'] - 16
        g['pitch'] = p = max(8, min(16, int(avail // max(1, s.ncols))))
        g['cell'] = p - 3
        g['gx'] = L + g['labels']
        g['gx1'] = g['gx'] + s.ncols * p - 3
        g['px'] = g['gx1'] + 16
        g['city'] = ay + 48                                   # building tops may reach this
        g['ground'] = ay + 78
        g['months'] = ay + 90                                 # baseline
        g['gy'] = ay + 96
        g['gy1'] = g['gy'] + 7 * p - 3
        g['legend'] = g['gy1'] + 14                           # baseline
        g['console'] = g['legend'] + 12
        g['split'] = L + round((R - L) * .6)
        return g

    def cell_xy(self, g, col, row):
        return g['gx'] + col * g['pitch'], g['gy'] + row * g['pitch']

    # ---- drawing
    def draw(self, cr, hover, kit):
        now = time.time()
        t = now - self.opened
        self.poll()
        self.hits = []
        self.kit, self.w = kit, WORDS.get(kit.vibe, WORDS['nightcity'])
        self.x2 = EXTRA.get(kit.vibe, EXTRA['nightcity'])
        hover = hover[3:] if hover and hover.startswith('gh:') else None
        d = self.data.d
        if not d:
            return self.empty(cr, now, hover)
        if self.stats_for is not d:
            self.stats, self.stats_for = Stats(d), d
        s = self.stats
        g = self.layout(s)
        hday = int(hover[4:]) if hover and hover.startswith('day:') and int(hover[4:]) < len(s.cells) else None
        hcol = s.cells[hday][0] if hday is not None else (int(hover[3:]) if hover and hover.startswith('wk:') else None)
        self.strip(cr, d, s, g, t)
        self.skyline(cr, d, s, g, t, hcol)
        self.months(cr, s, g)
        self.grid(cr, d, s, g, t, now, hday)
        self.profile(cr, s, g, t, hday)
        self.legend(cr, s, g)
        ax, ay, aw, ah = self.area
        y, bottom = g['console'], ay + ah
        self.feed_pane(cr, d, g['L'], y, g['split'] - g['L'] - 12, bottom - y, now, hover)
        cr.set_source_rgba(*kit.secondary, .18)
        cr.rectangle(g['split'], y, 1, bottom - y)
        cr.fill()
        self.side_pane(cr, d, g['split'] + 13, y, g['R'] - g['split'] - 13, bottom - y, now, hover)
        if hday is not None:
            self.day_tip(cr, s, g, hday)

    def empty(self, cr, now, hover):
        kit = self.kit
        ax, ay, aw, ah = self.area
        cx, cy = ax + aw / 2, ay + ah / 2
        kit.path(cr, cx - 250, cy - 40, 500, 124, 10)
        cr.set_source_rgba(*kit.ink, .94)
        cr.fill_preserve()
        cr.set_source_rgba(*kit.secondary, .3)
        cr.set_line_width(1)
        cr.stroke()
        if self.data.error and not self.data.busy:
            kit.text(cr, self.w['offline'], cx, cy - 6, 22, kit.accent, bold=True, align='center')
            kit.text(cr, fit(self.data.error, 76), cx, cy + 18, 10, kit.muted, font=MONO, align='center')
            kit.text(cr, 'check `gh auth status`, then sync again', cx, cy + 36, 10, kit.muted, font=MONO,
                     align='center')
            self.sync_button(cr, self.w['sync'], cx - 32, cy + 52, 64, 20, hover)
        else:
            kit.text(cr, self.w['dialing'] + '.' * (1 + int(now * 3) % 3), cx, cy + 6, 20, kit.secondary,
                     bold=True, align='center')
            if not self.data.busy:
                self.data.refresh()

    # ---- top band
    def strip(self, cr, d, s, g, t):
        kit, w, x2 = self.kit, self.w, self.x2
        L, R, y = g['L'], g['R'], g['stats']
        sw = (R - L) / 5
        slots = [('{:,}'.format(d['total']), w['contrib'], kit.accent, None),
                 (str(s.streak), x2['streak'] % s.best, kit.text_col, None),
                 (str(s.today), x2['today'] % round(s.avg), kit.text_col, 'moon'),
                 (str(s.week), w['week'], kit.text_col, 'bars'),
                 (str(d.get('pr_count', 0)), w['prs'], kit.warn if d.get('pr_count') else kit.text_col, None)]
        for i, (value, label, col, extra) in enumerate(slots):
            x = L + i * sw
            rise = ease((t - i * .05) / .45)
            if i:
                cr.set_source_rgba(*kit.secondary, .16)
                cr.rectangle(x - 12, y + 4, 1, 32)
                cr.fill()
            adv = kit.text(cr, value, x, y + 22, 22, col, bold=True, font='Orbitron', alpha=rise)
            kit.text(cr, label, x, y + 36, 8, kit.muted, font=MONO, alpha=rise)
            if extra == 'moon':                       # today's share of an average active day, as a moon phase
                self.moon(cr, x + adv + 16, y + 14, 7, (s.today / s.avg if s.avg else 0) * ease(t / 1.2), rise)
            elif extra == 'bars' and s.weeks:
                days = s.weeks[-1]
                top = max([c for _, c in days] + [1])
                for j, (_, c) in enumerate(days):
                    hh = 2 + 16 * c / top
                    cr.set_source_rgba(*(kit.accent if j == len(days) - 1 else kit.secondary), (.9 if c else .25) * rise)
                    cr.rectangle(x + adv + 10 + j * 6, y + 22 - hh, 4, hh)
                    cr.fill()

    def moon(self, cr, cx, cy, r, f, alpha):
        kit = self.kit
        f = min(1.0, max(0.0, f))
        cr.new_path()
        cr.set_source_rgba(*kit.muted, .22 * alpha)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        if f <= 0:
            return
        cr.save()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.clip()
        cr.set_source_rgba(*kit.warn, .95 * alpha)
        cr.arc(cx, cy, r, -math.pi / 2, math.pi / 2)                 # lit limb on the right
        k = (1 - 2 * f) * r * 1.33                                  # terminator: concave, flat, then convex
        cr.curve_to(cx + k, cy + r, cx + k, cy - r, cx, cy - r)
        cr.fill()
        cr.restore()

    def skyline(self, cr, d, s, g, t, hcol):
        """Each week's column of the grid wears its building: the old city, as a row of week totals."""
        kit = self.kit
        spire = kit.vibe == 'clair-obscur'
        tall = g['ground'] - g['city']
        lit = {'warn': [], 'secondary': [], 'accent': []}
        for i, total in enumerate(s.sums):
            x0, _ = self.cell_xy(g, i, 0)
            bw = g['cell']
            share = total / s.peak
            h = (3 + math.sqrt(share) * (tall - 3)) if total else 1.5
            h *= ease((t - .1 - i * .01) / .5)
            if h < .5:
                continue
            y0 = g['ground'] - h
            hot = hcol == i
            body = cairo.LinearGradient(0, y0, 0, g['ground'])
            body.add_color_stop_rgba(0, *mix(kit.ink, kit.secondary, .26 + (.2 if hot else 0)), 1)
            body.add_color_stop_rgba(1, *mix(kit.ink, kit.secondary, .06), 1)
            cr.set_source(body)
            if spire and total and h > 12:
                peak = min(bw * .8, h * .3)
                cr.move_to(x0, g['ground'])
                cr.line_to(x0, y0 + peak)
                cr.line_to(x0 + bw / 2, y0)
                cr.line_to(x0 + bw, y0 + peak)
                cr.line_to(x0 + bw, g['ground'])
                cr.close_path()
                roof = y0 + peak
            else:
                cr.rectangle(x0, y0, bw, h)
                roof = y0
            cr.fill_preserve()
            cr.set_source_rgba(*(kit.accent if hot else kit.secondary), .9 if hot else .22 + .3 * share)
            cr.set_line_width(1)
            cr.stroke()
            if total and h > 7:                       # windows: two lanes, lit by how busy the week was
                rows = int((g['ground'] - roof - 4) // 4)
                for r in range(rows):
                    for c in range(2):
                        k = noise(i, c, r, 1)
                        blink = int(t / (3 + noise(i, c, r, 9) * 9))
                        if (k < .1 + .75 * share ** .7) ^ (noise(i, c, r, blink + 7) < .05):
                            hue = noise(i, c, r, 3)
                            role = 'accent' if hue < .08 else 'secondary' if hue < .3 else 'warn'
                            lit[role].append((x0 + 2.5 + c * (bw - 6.5), roof + 3 + r * 4))
            if i == s.ncols - 1:                      # this week's beacon
                mx = x0 + bw / 2
                blink = .5 + .5 * math.sin(t * 4)
                cr.set_source_rgba(*kit.secondary, .6)
                cr.move_to(mx, roof)
                cr.line_to(mx, roof - 6)
                cr.stroke()
                cr.set_source_rgba(*kit.accent, .4 + .6 * blink)
                cr.arc(mx, roof - 6, 1.8, 0, 2 * math.pi)
                cr.fill()
            self.hits.append(('wk:%d' % i, x0, g['city'], bw, g['ground'] - g['city'],
                              'https://github.com/%s?tab=overview&from=%s&to=%s'
                              % (d.get('login', ''), s.weeks[i][0][0], s.weeks[i][-1][0])))
        for role, alpha in (('warn', .85), ('secondary', .8), ('accent', .9)):
            for x, y in lit[role]:
                cr.rectangle(x, y, 1.5, 2)
            cr.set_source_rgba(*getattr(kit, role), alpha)
            cr.fill()
        cr.set_source_rgba(*kit.secondary, .45)
        cr.rectangle(g['gx'] - 2, g['ground'], g['gx1'] - g['gx'] + 4, 1)
        cr.fill()

    def months(self, cr, s, g):
        kit = self.kit
        names = MOIS if kit.vibe == 'clair-obscur' else MONTHS
        end = -1e9
        for col, week in enumerate(s.weeks):
            first = next((dd for dd, _ in week if dd.endswith('-01')), None)
            if col == 0 and not first:
                first = week[0][0]
            if not first:
                continue
            x, _ = self.cell_xy(g, col, 0)
            if x < end + 6:
                continue
            end = x + kit.text(cr, names[int(first[5:7]) - 1], x, g['months'], 8, kit.muted, font=MONO)
        days = self.x2['daynames']
        for row in (1, 3, 5):
            _, y = self.cell_xy(g, 0, row)
            kit.text(cr, days[row], g['L'], y + g['cell'] - 2, 7.5, kit.muted, font=MONO)

    def cell_path(self, cr, x, y, size):
        """A day: the preset's own corner (square, round, cut), or a gilt lozenge in Clair Obscur."""
        kit = self.kit
        if kit.vibe == 'clair-obscur':
            h = size / 2 + .6
            cx, cy = x + size / 2, y + size / 2
            cr.move_to(cx, cy - h); cr.line_to(cx + h, cy); cr.line_to(cx, cy + h); cr.line_to(cx - h, cy)
            cr.close_path()
        elif kit.corners == 'round':
            r = min(3.0, size / 2)
            cr.new_sub_path()
            cr.arc(x + size - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + size - r, y + size - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + size - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
        elif kit.corners == 'cut':
            c = min(3.0, size / 3)
            cr.move_to(x + c, y); cr.line_to(x + size, y); cr.line_to(x + size, y + size - c)
            cr.line_to(x + size - c, y + size); cr.line_to(x, y + size); cr.line_to(x, y + c)
            cr.close_path()
        else:
            cr.rectangle(x, y, size, size)

    def paint_cells(self, cr, s, g, t=None):
        """All the days. With t, the grid is still arriving: a wave from the oldest week to today."""
        kit = self.kit
        size = g['cell']
        groups = {}
        glow = []
        for i, (col, row, _day, _c) in enumerate(s.cells):
            lv = s.levels[i]
            grow = 1.0 if t is None else ease((t - .15 - col * .012 - row * .02) / .35)
            if grow <= 0:
                continue
            x, y = self.cell_xy(g, col, row)
            k = size * grow
            groups.setdefault(lv, []).append((x + (size - k) / 2, y + (size - k) / 2, k))
            if lv == 4:
                glow.append((x + size / 2, y + size / 2, grow))
        for cx, cy, a in glow:                               # the busiest days bloom a little
            rg = cairo.RadialGradient(cx, cy, 0, cx, cy, size * 1.3)
            rg.add_color_stop_rgba(0, *kit.accent, .22 * a)
            rg.add_color_stop_rgba(1, *kit.accent, 0)
            cr.set_source(rg)
            cr.rectangle(cx - size * 1.3, cy - size * 1.3, size * 2.6, size * 2.6)
            cr.fill()
        for lv, rects in sorted(groups.items()):
            cr.new_path()
            for x, y, k in rects:
                self.cell_path(cr, x, y, k)
            if lv == 0:
                cr.set_source_rgba(*kit.muted, .13)
            else:
                cr.set_source_rgba(*mix(kit.ink, kit.accent, .35 + .65 * ALPHA[lv]), 1)
            cr.fill()

    def grid(self, cr, d, s, g, t, now, hday):
        kit = self.kit
        ax, ay, aw, ah = self.area
        if t < 1.4:
            self.paint_cells(cr, s, g, t)
        else:
            key = (id(d), kit.accent, kit.ink, kit.muted, kit.vibe, kit.corners, g['pitch'])
            if key != self.cache_key:
                self.cache = cairo.ImageSurface(cairo.FORMAT_ARGB32, ax + aw, g['gy1'] + 20)
                self.paint_cells(cairo.Context(self.cache), s, g)
                self.cache_key = key
            cr.set_source_surface(self.cache, 0, 0)
            cr.paint()
        size = g['cell']
        login = d.get('login', '')
        for i, (col, row, day, c) in enumerate(s.cells):
            x, y = self.cell_xy(g, col, row)
            self.hits.append(('day:%d' % i, x - 1, y - 1, g['pitch'], g['pitch'],
                              'https://github.com/%s?tab=overview&from=%s&to=%s' % (login, day, day)))
        if hday is not None:                                 # crosshair: the weekday row and the week column
            col, row = s.cells[hday][:2]
            x, y = self.cell_xy(g, col, row)
            cr.set_source_rgba(*kit.text_col, .07)
            cr.rectangle(g['gx'] - 2, y - 1.5, g['gx1'] - g['gx'] + 4, size + 3)
            cr.rectangle(x - 1.5, g['gy'] - 2, size + 3, row * g['pitch'] + 0.5)
            cr.rectangle(x - 1.5, y + size + 1.5, size + 3, g['gy1'] + 2 - (y + size + 1.5))
            cr.fill()
        settled = t >= 1.3                                   # rings wait for the wave to reach their day
        if settled and s.top_day is not None:                # the best day of the year wears a ring
            col, row = s.cells[s.top_day][:2]
            x, y = self.cell_xy(g, col, row)
            cr.new_path()
            self.cell_path(cr, x - 2, y - 2, size + 4)
            cr.set_source_rgba(*kit.warn, .9)
            cr.set_line_width(1)
            cr.stroke()
        self.fuse(cr, s, g, t)
        if settled and s.cells:                              # today
            col, row = s.cells[-1][:2]
            x, y = self.cell_xy(g, col, row)
            cr.new_path()
            self.cell_path(cr, x - 1.5, y - 1.5, size + 3)
            cr.set_source_rgba(*kit.text_col, .95)
            cr.set_line_width(1.2)
            cr.stroke()
        if hday is not None:
            col, row = s.cells[hday][:2]
            x, y = self.cell_xy(g, col, row)
            cr.new_path()
            self.cell_path(cr, x - 2, y - 2, size + 4)
            cr.set_source_rgba(*kit.text_col, 1)
            cr.set_line_width(1.5)
            cr.stroke()

    def fuse(self, cr, s, g, t):
        """The current streak as embers: a coal in each day, and a spark that hops through them to today,
        lighting every day it passes. On landing, today flares."""
        if not s.fuse or t < 1.2:
            return
        kit = self.kit
        half = g['cell'] / 2
        pts = []
        for i in s.fuse + ([len(s.cells) - 1] if s.fuse[-1] != len(s.cells) - 1 else []):
            col, row = s.cells[i][:2]
            x, y = self.cell_xy(g, col, row)
            pts.append((x + half, y + half))
        cr.new_path()
        for x, y in pts[:len(s.fuse)]:
            cr.arc(x, y, 1.5, 0, 2 * math.pi)
            cr.new_sub_path()
        cr.set_source_rgba(*kit.warn, .75)
        cr.fill()
        run, rest = 2.4 + len(pts) * .012, 2.4
        u = ((t - 1.2) % (run + rest)) / run
        if u <= 1:
            head = u * (len(pts) - 1)
            for k in range(int(head), max(-1, int(head) - 10), -1):
                f = (head - k) / 10                            # 0 at the spark, fading behind it
                x, y = pts[k]
                if k == int(head):
                    rg = cairo.RadialGradient(x, y, 0, x, y, half * 2.2)
                    rg.add_color_stop_rgba(0, *kit.text_col, .95)
                    rg.add_color_stop_rgba(.35, *kit.warn, .65)
                    rg.add_color_stop_rgba(1, *kit.warn, 0)
                    cr.set_source(rg)
                    cr.arc(x, y, half * 2.2, 0, 2 * math.pi)
                    cr.fill()
                else:
                    cr.new_path()
                    self.cell_path(cr, x - half, y - half, half * 2)
                    cr.set_source_rgba(*kit.warn, .55 * (1 - f) ** 1.5)
                    cr.fill()
        else:
            f = (u - 1) * run / rest
            x, y = pts[-1]
            cr.new_path()
            cr.arc(x, y, half + 2 + f * 18, 0, 2 * math.pi)
            cr.set_source_rgba(*kit.warn, .75 * (1 - f) ** 2)
            cr.set_line_width(1.5)
            cr.stroke()

    def profile(self, cr, s, g, t, hday):
        """Which weekdays you build on: the average day, one bar per row of the grid."""
        kit, x2 = self.kit, self.x2
        x, R = g['px'], g['R']
        kit.text(cr, x2['byday'], R, g['months'], 8, kit.muted, font=MONO, align='right')
        top = max(s.by_day + [1])
        hrow = s.cells[hday][1] if hday is not None else None
        bx = x + 26
        span = R - bx - 22
        for row, v in enumerate(s.by_day):
            _, y = self.cell_xy(g, 0, row)
            hot = hrow == row
            kit.text(cr, x2['daynames'][row][:2], x, y + g['cell'] - 2, 7.5, kit.text_col if hot else kit.muted,
                     font=MONO)
            cr.set_source_rgba(*kit.muted, .14)
            cr.rectangle(bx, y + 3, span, g['cell'] - 6)
            cr.fill()
            cr.set_source_rgba(*mix(kit.ink, kit.accent, .4 + .6 * v / top), 1)
            cr.rectangle(bx, y + 3, span * v / top * ease((t - .4 - row * .05) / .6), g['cell'] - 6)
            cr.fill()
            kit.text(cr, '%d' % round(v), R, y + g['cell'] - 2, 7.5, kit.text_col if hot else kit.muted,
                     font=MONO, align='right')

    def legend(self, cr, s, g):
        kit, x2 = self.kit, self.x2
        y = g['legend']
        x = g['gx'] + kit.text(cr, x2['less'], g['gx'], y, 7.5, kit.muted, font=MONO) + 6
        k = 9
        for lv in range(5):
            cr.new_path()
            self.cell_path(cr, x, y - k + 1, k)
            if lv:
                cr.set_source_rgba(*mix(kit.ink, kit.accent, .35 + .65 * ALPHA[lv]), 1)
            else:
                cr.set_source_rgba(*kit.muted, .13)
            cr.fill()
            x += k + 3
        x += 3 + kit.text(cr, x2['more'], x + 3, y, 7.5, kit.muted, font=MONO)
        if s.top_day is None:
            return
        best = s.cells[s.top_day]
        names = MOIS if kit.vibe == 'clair-obscur' else MONTHS
        bd = date.fromisoformat(best[2])
        note = x2['legend'] % (s.active, best[3], '%d %s' % (bd.day, names[bd.month - 1]), s.streak)
        kit.text(cr, note, g['gx1'], y, 7.5, kit.muted, font=MONO, align='right')

    def day_tip(self, cr, s, g, i):
        kit, x2 = self.kit, self.x2
        ax, ay, aw, ah = self.area
        col, row, day, c = s.cells[i]
        x, y = self.cell_xy(g, col, row)
        dd = date.fromisoformat(day)
        names = MOIS if kit.vibe == 'clair-obscur' else MONTHS
        head = '%s %d %s %d' % (x2['daynames'][row], dd.day, names[dd.month - 1], dd.year)
        week0 = date.fromisoformat(s.weeks[col][0][0])
        sub = x2['tip_week'] % ('%d %s' % (week0.day, names[week0.month - 1]), s.sums[col])
        bw, bh = 168, 52
        tx = x + g['pitch'] + 8
        if tx + bw > g['R']:
            tx = x - bw - 8
        ty = min(max(ay + 2, y + g['cell'] / 2 - bh / 2), g['console'] - bh)
        kit.path(cr, tx, ty, bw, bh, 6)
        cr.set_source_rgba(*kit.ink, .97)
        cr.fill_preserve()
        cr.set_source_rgba(*kit.accent, .85)
        cr.set_line_width(1)
        cr.stroke()
        kit.text(cr, head, tx + 10, ty + 15, 8, kit.muted, font=MONO)
        kit.text(cr, self.w['contribs'] % c, tx + 10, ty + 32, 14, kit.text_col, bold=True)
        kit.text(cr, sub, tx + 10, ty + 45, 8, kit.muted, font=MONO)

    # ---- the console
    def mono(self, cr, bold=False, size=FS):
        cr.select_font_face(MONO, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        return cr.text_extents('M').x_advance

    def pane_head(self, cr, x, y, w, title, live=False, right=None):
        kit = self.kit
        adv = kit.text(cr, title, x, y + 13, 9, kit.secondary, font=MONO, bold=True)
        if live:
            pulse = .5 + .5 * math.sin(time.time() * 3)
            cr.set_source_rgba(*kit.accent, .4 + .6 * pulse)
            cr.arc(x + adv + 8, y + 10, 2.5, 0, 2 * math.pi)
            cr.fill()
        if right:
            kit.text(cr, right, x + w, y + 13, 8, kit.muted, font=MONO, align='right')
        cr.set_source_rgba(*kit.secondary, .25)
        cr.rectangle(x, y + HEAD, w, 1)
        cr.fill()

    def pip(self, cr, x, y, state, now):
        """CI status: the kit's drawn mark, shared by every widget."""
        self.kit.ui.pip(cr, x, y, state, now)

    def dashes(self, cr, x, y, w):
        cr.set_source_rgba(*self.kit.muted, .3)
        for k in range(0, int(w), 4):
            cr.rectangle(x + k, y, 2, 1)
        cr.fill()

    def diff(self, cr, x, y, w, add, rm):
        """Lines added (secondary) and removed (accent); 2000 changed lines fill the cell."""
        kit = self.kit
        if add is None and rm is None:
            return self.dashes(cr, x, y - 1, w)
        add, rm = add or 0, rm or 0
        total = add + rm
        size = w * min(1, math.log10(1 + total) / 3.3)
        fa = add / total if total else 0
        cr.set_source_rgba(*kit.muted, .18)
        cr.rectangle(x, y - 3, w, 4)
        cr.fill()
        cr.set_source_rgba(*kit.secondary, .9)
        cr.rectangle(x, y - 3, size * fa, 4)
        cr.fill()
        cr.set_source_rgba(*kit.accent, .9)
        cr.rectangle(x + size * fa, y - 3, size * (1 - fa), 4)
        cr.fill()

    def feed_pane(self, cr, d, x, y, w, h, now, hover):
        kit = self.kit
        items = d.get('feed') or []
        self.pane_head(cr, x, y, w, self.w['feed'], live=True, right=self.x2['events'] % len(items))
        if not items:
            kit.text(cr, self.w['quiet'], x, y + HEAD + 20, FS, kit.muted, font=MONO)
            return
        adv = self.mono(cr)
        c_when, c_verb, c_repo, c_ref, c_msg = 0, 5, 13, 28, 36      # columns, in characters after the pip
        diff_w = 40
        gx = x + 16
        msg_x = gx + c_msg * adv
        msg_chars = max(8, int((x + w - diff_w - 12 - msg_x) // adv))
        login = d.get('login')
        ry, bottom = y + HEAD + 2, y + h
        for k, it in enumerate(items):
            key = 'feed:%d' % k
            hot = hover == key
            title = ' '.join(str(it.get('title', '')).split())
            two = hot and len(title) > msg_chars
            rh = ROW * 2 - 6 if two else ROW
            if ry + rh > bottom:
                break
            self.hits.append((key, x - 4, ry, w + 8, rh, it.get('url')))
            if hot:
                kit.path(cr, x - 4, ry + 1, w + 8, rh - 2, 4)
                cr.set_source_rgba(*kit.accent, .10)
                cr.fill()
            elif k % 2:
                cr.set_source_rgba(*kit.secondary, .035)
                cr.rectangle(x - 4, ry, w + 8, rh)
                cr.fill()
            base = ry + 16
            start = self.typing.get(it['id'], 0)
            reveal = int((now - start) * TYPE_RATE) if now >= start else 0
            verb = self.w['verbs'].get(it['kind'], it['kind'].upper())
            role = {'push': kit.secondary, 'merged': kit.accent, 'opened': kit.warn, 'issue': kit.warn,
                    'release': kit.accent, 'star': kit.warn}.get(it['kind'], kit.muted)
            ref = it.get('sha') or ''
            cells = [(c_when, ago(it['when'], now)[:4], kit.muted, 1, False),
                     (c_verb, verb[:7], role, 1, True),
                     (c_repo, fit(short(it['repo'], login), 14), kit.text_col, 1, False),
                     (c_ref, ref[:7] if ref else '—', kit.muted, .9 if ref else .4, False)]
            if reveal > 0:
                self.pip(cr, x + 5, base - 4, it.get('ci') if it['kind'] == 'push' else None, now)
            for off, s, col, a, bold in cells:
                txt = s[:max(0, reveal - off)]
                if txt:
                    self.mono(cr, bold)
                    cr.set_source_rgba(*col, a)
                    cr.move_to(gx + off * adv, base)
                    cr.show_text(txt)
            self.mono(cr)
            lines = wrap2(title, msg_chars) if two else [fit(title, msg_chars)]
            for li, line in enumerate(lines):
                txt = line[:max(0, reveal - c_msg - li * msg_chars)]
                if txt:
                    cr.set_source_rgba(*(kit.text_col if hot else mix(kit.text_col, kit.muted, .25)), 1)
                    cr.move_to(msg_x, base + li * (ROW - 6))
                    cr.show_text(txt)
            total = c_msg + len(lines[0])
            if reveal < total:
                if now >= start:                                     # the cursor rides the typing head
                    cr.set_source_rgba(*kit.accent, .9)
                    cr.rectangle(gx + min(reveal, total) * adv, base - 9, adv - 1, 11)
                    cr.fill()
            elif it['kind'] == 'push':
                self.diff(cr, x + w - diff_w, base - 3, diff_w, it.get('add'), it.get('rm'))
            else:
                self.dashes(cr, x + w - diff_w, base - 4, diff_w)
            ry += rh

    def side_pane(self, cr, d, x, y, w, h, now, hover):
        kit = self.kit
        tabs = (('prs', '%s %d' % (self.w['tab_prs'], d.get('pr_count', 0))), ('repos', self.w['tab_repos']))
        tx = x
        for key, label in tabs:
            on = self.tab == key
            hot = hover == 'tab:' + key
            adv = kit.text(cr, label, tx, y + 13, 9, kit.text_col if on or hot else kit.muted, font=MONO, bold=on)
            self.hits.append(('tab:' + key, tx - 4, y, adv + 8, HEAD, None))
            if on:
                cr.set_source_rgba(*kit.accent, .95)
                cr.rectangle(tx, y + HEAD - 1, adv, 2)
                cr.fill()
            tx += adv + 16
        cr.set_source_rgba(*kit.secondary, .25)
        cr.rectangle(x, y + HEAD, w, 1)
        cr.fill()
        label = (SPIN[int(now * 10) % len(SPIN)] + ' ' if self.data.busy else '') + self.w['sync']
        self.sync_button(cr, label, x + w - 58, y, 58, 17, hover)
        adv = self.mono(cr)
        login = d.get('login')
        fade = ease((now - self.opened - .8) / .6)
        ry, bottom = y + HEAD + 2, y + h
        if self.tab == 'prs':
            prs = d.get('prs') or []
            if not prs:
                kit.text(cr, self.w['none'], x, ry + 16, FS, kit.muted, font=MONO)
            chars = int((w - 16) // adv)
            for k, pr in enumerate(prs):
                key = 'pr:%d' % k
                hot = hover == key
                lines = wrap2(pr['title'], chars) if hot and len(pr['title']) > chars else [fit(pr['title'], chars)]
                rh = 40 + (len(lines) - 1) * 16
                if ry + rh > bottom:
                    break
                self.hits.append((key, x - 4, ry, w + 8, rh, pr['url']))
                if hot:
                    kit.path(cr, x - 4, ry + 1, w + 8, rh - 2, 4)
                    cr.set_source_rgba(*kit.accent, .10)
                    cr.fill()
                if fade > .05:
                    self.pip(cr, x + 5, ry + 12, pr.get('ci'), now)
                self.mono(cr, True)
                for li, line in enumerate(lines):
                    cr.set_source_rgba(*(kit.muted if pr['draft'] else kit.text_col), fade)
                    cr.move_to(x + 16, ry + 16 + li * 16)
                    cr.show_text(line)
                self.mono(cr)
                my = ry + 32 + (len(lines) - 1) * 16
                cr.set_source_rgba(*kit.muted, .9 * fade)
                cr.move_to(x + 16, my)
                cr.show_text('#%d · %s' % (pr['number'], fit(short(pr['repo'], login), 24)))
                review = {'APPROVED': ('approved', kit.secondary), 'CHANGES_REQUESTED': ('changes', kit.accent),
                          'REVIEW_REQUIRED': ('review', kit.warn)}.get(pr.get('review'))
                tag, col = review if review else (('draft', kit.muted) if pr['draft'] else (None, None))
                if tag:
                    tw = len(tag) * adv * .85 + 12
                    kit.path(cr, x + w - tw, my - 10, tw, 14, 3)
                    cr.set_source_rgba(*col, .16 * fade)
                    cr.fill_preserve()
                    cr.set_source_rgba(*col, .7 * fade)
                    cr.set_line_width(1)
                    cr.stroke()
                    kit.text(cr, tag, x + w - tw / 2, my, 8, col, font=MONO, align='center', alpha=fade)
                ry += rh
        else:
            repos = d.get('repos') or []
            top = max([r['commits'] for r in repos] + [1])
            for k, r in enumerate(repos):
                if ry + ROW > bottom:
                    break
                key = 'repo:%d' % k
                hot = hover == key
                self.hits.append((key, x - 4, ry, w + 8, ROW, r['url']))
                if hot:
                    kit.path(cr, x - 4, ry + 1, w + 8, ROW - 2, 4)
                    cr.set_source_rgba(*kit.accent, .10)
                    cr.fill()
                base = ry + 16
                cr.new_path()
                cr.set_source_rgba(*(kit.secondary if r['private'] else kit.muted), .8)
                if r['private']:
                    cr.rectangle(x + 2, base - 7, 6, 6)
                else:
                    cr.arc(x + 5, base - 4, 2, 0, 2 * math.pi)
                cr.fill()
                self.mono(cr)
                cr.set_source_rgba(*kit.text_col, fade)
                cr.move_to(x + 16, base)
                cr.show_text(fit(short(r['repo'], login), 20))
                label = str(r['commits'])
                bx = x + 16 + 21 * adv
                bw = w - (bx - x) - 5 * adv
                grow = ease((now - self.opened - .6 - k * .07) / .8)
                cr.set_source_rgba(*kit.muted, .18)
                cr.rectangle(bx, base - 6, bw, 4)
                cr.fill()
                cr.set_source_rgba(*mix(kit.ink, kit.accent, .4 + .6 * r['commits'] / top), 1)
                cr.rectangle(bx, base - 6, bw * r['commits'] / top * grow, 4)
                cr.fill()
                cr.set_source_rgba(*kit.text_col, fade)
                cr.move_to(x + w - adv * len(label), base)
                cr.show_text(label)
                ry += ROW

    def sync_button(self, cr, label, x, y, w, h, hover):
        busy = self.data.busy
        self.kit.ui.button(cr, x, y, w, h, self.w['sync'], icon='sync', size=9,
                           state='on' if busy else ('hover' if hover == 'sync' else 'idle'))
        self.hits.append(('sync', x, y, w, h, None))


def wrap2(s, n):
    s = ' '.join(str(s).split())
    if len(s) <= n:
        return [s]
    cut = s.rfind(' ', 0, n)
    cut = cut if cut > n * .5 else n
    return [s[:cut], fit(s[cut:].strip(), n)]


def open_url(url):
    """Ask the user manager to open it: a browser forked from this sandboxed widget would crash."""
    try:
        subprocess.Popen(['systemd-run', '--user', '--quiet', '--collect', '--no-block', '--slice=app.slice',
                          '--', 'xdg-open', url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
