#!/usr/bin/env python3
"""Night City AI usage fetcher.

Reads Claude and Codex rate-limit usage using the local
logins the CLIs already store, and writes a flat key=value cache that the conky
panel (ai.conf / neon.lua) draws. Tokens are only read, never refreshed or printed.

Output: ~/.cache/nightcity/ai-usage.txt   (last good values are kept on errors)
"""
import glob
import json
import os
import time
import urllib.request

HOME = os.path.expanduser('~')
OUT_DIR = os.path.join(HOME, '.cache', 'nightcity')
OUT = os.path.join(OUT_DIR, 'ai-usage.txt')
LOCK = '/tmp/nightcity-ai-usage.lock'


def get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def iso_to_epoch(s):
    from datetime import datetime
    return int(datetime.fromisoformat(s).timestamp())


def claude():
    creds = json.load(open(os.path.join(HOME, '.claude', '.credentials.json')))['claudeAiOauth']
    out = {'claude_plan': (creds.get('rateLimitTier') or creds.get('subscriptionType') or '')}
    if creds.get('expiresAt', 0) / 1000 < time.time():
        out['claude_err'] = 'login expired, open Claude Code'
        return out
    d = get_json('https://api.anthropic.com/api/oauth/usage', {
        'Authorization': 'Bearer ' + creds['accessToken'],
        'anthropic-beta': 'oauth-2025-04-20',
        'User-Agent': 'nightcity-usage/1.0',
    })
    # `limits` lists every window the plan has: weekly_all, plus model-scoped weekly caps
    # (e.g. Fable). A 5-hour window only shows up here if Anthropic brings it back.
    for lim in d.get('limits') or []:
        scope = ((lim.get('scope') or {}).get('model') or {}).get('display_name')
        if lim.get('kind') == 'weekly_all':
            name = 'week'
        elif scope:
            name = scope.lower().replace(' ', '_')
        elif lim.get('group') == 'session' or 'five' in (lim.get('kind') or ''):
            name = '5h'
        else:
            continue
        if lim.get('percent') is not None:
            out[f'claude_{name}'] = float(lim['percent'])
            if lim.get('resets_at'):
                out[f'claude_{name}_reset'] = iso_to_epoch(lim['resets_at'])
    if 'claude_week' not in out:                        # older response shape
        w = d.get('seven_day') or {}
        if w.get('utilization') is not None:
            out['claude_week'] = round(float(w['utilization']), 1)
            out['claude_week_reset'] = iso_to_epoch(w['resets_at'])
    # usage credits ("extra usage"): what is spent past the plan limits
    spend = d.get('spend') or {}
    if spend:
        money = lambda m: (m or {}).get('amount_minor', 0) / 10 ** (m or {}).get('exponent', 2)
        out['claude_extra_on'] = int(bool(spend.get('enabled')))
        out['claude_extra_used'] = round(money(spend.get('used')), 2)
        out['claude_extra_limit'] = round(money(spend.get('limit')), 2)
        if spend.get('balance'):
            out['claude_extra_balance'] = round(money(spend['balance']), 2)
    return out


def codex_from_sessions():
    """Fallback: newest rate_limits event Codex logged locally."""
    files = sorted(glob.glob(os.path.join(HOME, '.codex', 'sessions', '*', '*', '*', '*.jsonl')),
                   key=os.path.getmtime, reverse=True)
    for f in files[:5]:
        for line in reversed(open(f, errors='ignore').read().splitlines()):
            if '"rate_limits"' not in line:
                continue
            try:
                rl = json.loads(line)['payload']['rate_limits']
            except Exception:
                continue
            out = {}
            for key, name in (('primary', '5h'), ('secondary', 'week')):
                w = rl.get(key) or {}
                if w.get('used_percent') is not None:
                    out[f'codex_{name}'] = float(w['used_percent'])
                    out[f'codex_{name}_reset'] = int(w['resets_at'])
            if out:
                return out
    return {}


def codex():
    auth = json.load(open(os.path.join(HOME, '.codex', 'auth.json')))
    t = auth.get('tokens') or {}
    try:
        d = get_json('https://chatgpt.com/backend-api/wham/usage', {
            'Authorization': 'Bearer ' + t['access_token'],
            'ChatGPT-Account-Id': t.get('account_id', ''),
            'User-Agent': 'nightcity-usage/1.0',
        })
    except Exception as e:
        out = codex_from_sessions()
        out['codex_err'] = 'live check failed, showing last session'
        return out
    out = {'codex_plan': d.get('plan_type', '')}
    rl = d.get('rate_limit') or {}
    for key, name in (('primary_window', '5h'), ('secondary_window', 'week')):
        w = rl.get(key) or {}
        if w.get('used_percent') is not None:
            out[f'codex_{name}'] = float(w['used_percent'])
            out[f'codex_{name}_reset'] = int(w['reset_at'])
    return out


def main():
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 120:
        return  # another fetch is running
    open(LOCK, 'w').close()
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        old = {}
        if os.path.exists(OUT):
            for line in open(OUT):
                if '=' in line:
                    k, v = line.rstrip('\n').split('=', 1)
                    old[k] = v
        new = dict(old)
        for prefix, fn in (('claude', claude), ('codex', codex)):
            new.pop(prefix + '_err', None)
            try:
                got = fn()
                if got is None:                       # not configured: drop old values
                    for k in [k for k in new if k.startswith(prefix + '_')]:
                        del new[k]
                    continue
                if not (prefix + '_err') in got:      # a full answer replaces every old key,
                    for k in [k for k in new if k.startswith(prefix + '_')]:
                        del new[k]                    # so windows that vanished (5h) go away
                new.update({k: str(v) for k, v in got.items()})
                new[prefix + '_updated'] = str(int(time.time()))
            except Exception as e:
                new[prefix + '_err'] = (type(e).__name__ + ': ' + str(e))[:60]
        new['updated'] = str(int(time.time()))
        tmp = OUT + '.tmp'
        with open(tmp, 'w') as f:
            f.write(''.join(f'{k}={v}\n' for k, v in sorted(new.items())))
        os.replace(tmp, OUT)
    finally:
        os.remove(LOCK)


if __name__ == '__main__':
    main()
