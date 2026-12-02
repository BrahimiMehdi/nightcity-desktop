---
name: "Night City widget themes"
description: "A native GTK/Cairo theme extension for the existing desktop widgets."
colors:
  cyberpunk-accent: "#ff2a4d"
  cyberpunk-secondary: "#2de2e6"
  cyberpunk-background: "#0d0f1a"
  cyberpunk-text: "#e6e9f2"
  cyberpunk-muted: "#6b7089"
  cyberpunk-warning: "#ffb84d"
  cyberpunk-active-fill: "#1a0910"
  cyberpunk-hover-fill: "#10121f"
  nord-accent: "#88c0d0"
  nord-secondary: "#b9b2de"
  nord-background: "#242933"
  nord-text: "#eceff4"
  nord-muted: "#a9b4c7"
  nord-warning: "#ebcb8b"
  nord-active-fill: "#303e4b"
  nord-hover-fill: "#333d4c"
  ember-accent: "#ffb878"
  ember-secondary: "#e8998a"
  ember-background: "#251c1b"
  ember-text: "#f4eadb"
  ember-muted: "#b5a698"
  ember-warning: "#f3cf78"
  ember-active-fill: "#49302a"
  ember-hover-fill: "#382925"
  matrix-accent: "#70ef9a"
  matrix-secondary: "#b6e389"
  matrix-background: "#09130d"
  matrix-text: "#e3f4e7"
  matrix-muted: "#97b19d"
  matrix-warning: "#f1d177"
  matrix-active-fill: "#143421"
  matrix-hover-fill: "#17281c"
  academia-accent: "#d1ad73"
  academia-secondary: "#a7ba95"
  academia-background: "#171512"
  academia-text: "#f1e6d3"
  academia-muted: "#b2a48f"
  academia-warning: "#edc382"
  academia-active-fill: "#382d20"
  academia-hover-fill: "#29251e"
  neko-accent: "#f5b8a4"
  neko-secondary: "#d1b7f1"
  neko-background: "#211925"
  neko-text: "#f8edf4"
  neko-muted: "#bca8ba"
  neko-warning: "#f4ce89"
  neko-active-fill: "#443044"
  neko-hover-fill: "#322639"
  sakura-accent: "#f1aac6"
  sakura-secondary: "#c0b9ef"
  sakura-background: "#241c2c"
  sakura-text: "#f8edf6"
  sakura-muted: "#b5a4bd"
  sakura-warning: "#edc48c"
  sakura-active-fill: "#453043"
  sakura-hover-fill: "#33273c"
  moss-accent: "#b4d29b"
  moss-secondary: "#e4c597"
  moss-background: "#18221c"
  moss-text: "#eef2e4"
  moss-muted: "#a8b8a3"
  moss-warning: "#e8c473"
  moss-active-fill: "#30402b"
  moss-hover-fill: "#283329"
  tide-accent: "#8ccee4"
  tide-secondary: "#a7dfd0"
  tide-background: "#12232e"
  tide-text: "#e9f3f6"
  tide-muted: "#9fb9c6"
  tide-warning: "#ecc58d"
  tide-active-fill: "#24404f"
  tide-hover-fill: "#213440"
typography:
  preview-title:
    fontFamily: "Rajdhani"
    fontSize: "22px"
    fontWeight: 700
  preview-station:
    fontFamily: "Rajdhani"
    fontSize: "18px"
    fontWeight: 700
  preview-label:
    fontFamily: "Rajdhani"
    fontSize: "13px"
    fontWeight: 700
rounded:
  nord: "18px"
  ember: "12px"
  matrix: "0px"
  academia: "0px"
  neko: "28px"
  sakura: "20px"
  moss: "14px"
  tide: "22px"
spacing:
  picker-gap: "16px"
  picker-padding: "24px"
components:
  nord-preview:
    backgroundColor: "{colors.nord-background}"
    textColor: "{colors.nord-text}"
    rounded: "{rounded.nord}"
    height: "164px"
  ember-preview:
    backgroundColor: "{colors.ember-background}"
    textColor: "{colors.ember-text}"
    rounded: "{rounded.ember}"
    height: "164px"
  matrix-preview:
    backgroundColor: "{colors.matrix-background}"
    textColor: "{colors.matrix-text}"
    rounded: "{rounded.matrix}"
    height: "164px"
  academia-preview:
    backgroundColor: "{colors.academia-background}"
    textColor: "{colors.academia-text}"
    rounded: "{rounded.academia}"
    height: "164px"
  neko-preview:
    backgroundColor: "{colors.neko-background}"
    textColor: "{colors.neko-text}"
    rounded: "{rounded.neko}"
    height: "164px"
  sakura-preview:
    backgroundColor: "{colors.sakura-background}"
    textColor: "{colors.sakura-text}"
    rounded: "{rounded.sakura}"
    height: "164px"
  moss-preview:
    backgroundColor: "{colors.moss-background}"
    textColor: "{colors.moss-text}"
    rounded: "{rounded.moss}"
    height: "164px"
  tide-preview:
    backgroundColor: "{colors.tide-background}"
    textColor: "{colors.tide-text}"
    rounded: "{rounded.tide}"
    height: "164px"
---

# Design System: Night City widget themes

## Overview

This extension gives the existing five custom desktop widgets nine coordinated palettes while preserving their layout and controls. Cyberpunk retains each widget’s original colors and cut geometry; The other eight presets change the shared semantic colors and panel silhouette.

The theme picker uses native GTK 3 controls and a Cairo-rendered radio sample. Each preset's wallpapers (linked, downloaded on first use) are fitted to the active screen layout when applied. Its controls follow the installed desktop GTK theme; the palette presets style the widgets and sample rather than supplying a new GTK control skin.

**Key Characteristics:**

- Nine complete semantic palettes.
- Existing widget composition and interaction preserved.
- Native GTK controls with a Cairo preview.
- Orientation-aware wallpapers matched to the active screens.
- Live token reload without interrupting radio playback.

## Colors

Presets provide the same semantic roles; the frontmatter records their source hex values without redefining the incumbent widget colors.

### Primary

`*-accent` is the headline and active meter color: Cyberpunk red, Nord frost blue, Ember amber, Matrix phosphor green, Academia brass, Neko peach, Sakura rose, Moss sage, and Tide pale cyan.

### Secondary

`*-secondary` supplies outlines and supporting labels: Cyberpunk cyan, Nord lavender, Ember muted vermilion, Matrix pale green, Academia sage, Neko lavender, Sakura lavender, Moss warm cream, and Tide sea glass.

### Tertiary

`*-warning` carries the warning role: amber or warm yellow according to the selected preset.

### Neutral

`*-background` is the panel surface; `*-text` is primary readable content; `*-muted` is supporting information and inactive meter segments. `*-active-fill` and `*-hover-fill` are interaction surfaces shared by widgets that expose those roles.

**The Original Palette Rule.** Cyberpunk restores each widget’s captured original constants. Its preset colors describe the picker sample and shared configuration, not a forced normalization of the original widgets.



| Preset | Visual character | Corners | Radius | Background opacity |
| --- | --- | --- | --- | --- |
| Cyberpunk | Your original red and cyan, with cut corners. | cut | Incumbent cut distance | 0.80 |
| Nord · Winter Anime | Wintry anime scenery, frost blue, lavender and rounded slate surfaces. | round | 18px | 0.94 |
| Ember · Lantern Night | Spirited Away lanterns, warm amber, vermilion and charcoal surfaces. | round | 12px | 0.95 |
| Matrix | Phosphor green, deep black, crisp square edges. | square | 0px | 0.93 |
| Dark Academia | Candlelit libraries, aged leather, parchment and brass. | square | 0px | 0.96 |
| Neko | Cats, warm cream and peach on soft plum; pillowy rounded corners. | round | 28px | 0.94 |
| Sakura | Cherry blossom anime scenery, rose petals and lavender dusk. | round | 20px | 0.92 |
| Moss | Quiet Ghibli woods, sage leaves and warm woodland light. | round | 14px | 0.94 |
| Tide | Anime seaside scenes, sea glass and pale sky on deep ocean blue. | round | 22px | 0.93 |

## Typography

The Cairo preview uses Rajdhani bold, with `preview-title` for “RADIO PORT,” `preview-station` for the station name, and `preview-label` for supporting broadcast information. Its text baselines are 38, 79, and 104 pixels, and each label begins 24 pixels from the preview’s left edge.

The picker title uses GTK markup at `xx-large` and bold. All other picker controls inherit desktop GTK typography. Existing widget typography remains authoritative; this extension does not establish a new global type scale.

## Layout

The picker opens at a default size of 520 × 560 pixels, with `picker-padding` around a single vertical stack and `picker-gap` between children. It presents title, description, preset choice, preset note, expanding rendered sample, opacity control, automatic wallpaper checkbox, Apply theme button, and status. The preview requests 460 × 170 pixels; its panel uses the allocated width minus 2 pixels and a height of 164 pixels. There are no web breakpoints.

The sample meter contains 24 segments at a baseline of 130 pixels, each 8 pixels high with a 4-pixel gap. Sixteen use the accent; eight use the muted role. It is a static palette sample rather than live audio visualization.

### Desktop widget layout

No widget hard-codes its position. `~/.config/nightcity/widgets.json` names the monitor, the reading order and, per widget, `enabled`, `scale` and `minimized`; `nightcity_layout.compute()` turns that plus the live monitor geometry into placements. Widgets flow top to bottom in columns as wide as the widest widget; narrow ones (radio, AI link) share a row; minimized widgets become 184 × 30 pills gathered in a tray row on top; when the set does not fit the monitor, every widget shrinks together until it does. Rotating or swapping the monitor reflows everything.

- GTK widgets create a `Shell` before connecting their handlers: it places and scales the window, rescales pointer coordinates, draws the pill when minimized, opens the right-click menu (minimize, size, widgets on/off, monitor) and handles Ctrl+scroll resizing. Their drawing code keeps working in native pixels (`W`, `H`), never in allocation size.
- Conky widgets read `~/.cache/nightcity/layout.lua` through `~/.config/conky/cyberpunk/layout.lua`, which scales fonts, offsets and bars in `conky.text`. `widgets.py daemon` (nightcity-layout.service) writes that file, restarts conky when its spot changes, starts and stops services, and shows the pill for a minimized conky widget.
- New widget: add it to `WIDGETS` in `nightcity_layout.py` (title, unit, native size), create a `Shell` in its window, and add its unit to `nightcity.target` with the `layout.conf` drop-in (`ExecCondition=widgets.py check <id>`).
- GPU: every redraw of a desktop widget costs a full compositor frame. Animated widgets schedule frames with `Beat` on a shared 12 Hz wall-clock grid, so one composited frame carries several widgets; they redraw only the region that changed (`shell.queue_area`), and stop redrawing while minimized or fully covered by a window.

## Elevation & Depth

The extension draws flat panel surfaces with a one-pixel secondary outline; the preview contains no shadow. Actual widget backgrounds use the selected opacity, while the Cairo picker sample is filled opaquely. Preset background opacity follows the installed palette table below. At Cyberpunk’s default value, the helper preserves each widget’s original background alpha. GTK control depth and state styling come from the desktop theme.

## Shapes

Cyberpunk uses diagonally cut top-left and bottom-right corners with the incumbent widget’s cut distance; the sample uses 16 pixels. Its JSON `radius` field is not used to determine that cut. Nord, Ember, Neko, Sakura, Moss, and Tide use their rounded radius tokens; Matrix and Academia use square edges. Rounded radii and cut distances are clamped to half the panel width or height by the shared drawing helper.

**The Shared Geometry Rule.** Use the same theme path helper for widget and preview geometry so a preset has a consistent silhouette.

## Components

### Native picker controls

The preset selector is GTK ComboBoxText with Cyberpunk, Nord, Ember, and Matrix presented in that order. Selecting a preset updates its description, resets the opacity to that preset’s default, and redraws the sample. Academia, Moss, Neko, Sakura, and Tide follow in sorted preset-file order. Further preset files are listed afterward.

The opacity slider spans 0.30–1.00 in increments of 0.05 and displays two decimal places. It changes the pending applied opacity; the sample remains opaque. The automatic wallpaper checkbox filters to image formats supported by GdkPixbuf. Apply theme commits the selected settings and reports success or errors in the status label. Hover, focus, and disabled rendering are native GTK responsibilities, with no extension CSS overrides.

### Rendered radio sample

The preview combines a themed panel, accent heading, text station name, secondary subtitle, and segmented meter. It previews colors and shape, without borrowing or changing the widget’s playback state. The sidecar’s HTML/CSS samples are portable representations of this Cairo output, not source GTK implementations.

### Automatic wallpapers

Each theme names its own wallpapers (see `docs/THEMES.md` in the repository): a `portrait` image for screens taller than wide and a `landscape` one for the rest, each either a local `file` or a `url` downloaded once into `~/.cache/nightcity/wallpapers/src/`, with optional `brightness`, `centering` and `scrim`. Images are not shipped with the code; they belong to their artists, credited in each theme file.

At apply time, `xrandr --query` supplies the active monitors. Each screen receives its orientation's image (or the only one there is), cropped to cover the screen with EXIF orientation honoured and Lanczos resampling, then darkened by its `brightness` (default 0.48 portrait, 0.80 landscape). A `scrim` fades the top of a portrait image into the theme background behind the HUD. One RGB canvas spans all monitors, gaps filled with the background role, and is cached in `~/.cache/nightcity/wallpapers/` keyed by theme, colours, layout and sources. Cinnamon shows it in spanned mode. The picker's card thumbnails use the images already on disk.

### Live theme application

Palette JSON files live in `~/.config/nightcity/themes/`. Applying a theme atomically saves `theme.json` and `theme.lua`; the Python widgets poll for token changes every 500 milliseconds and redraw when a valid update arrives. Invalid edits retain the last valid theme. Only the Conky HUD and calendar services are restarted to refresh their text palette; the Python widgets and radio remain running. Automatic wallpaper composition uses Cinnamon’s background setting in spanned mode. A manually specified `wallpaper` path remains supported by the application function when `auto_wallpaper` is false, using zoom mode; the picker no longer exposes a manual file chooser.

Launch “Widget Themes” or run `nightcity theme`; `nightcity theme apply <id>` applies a preset directly and `nightcity theme list` lists them. `nightcity theme studio` opens the Theme Studio to make your own.

### Vibes

A preset may carry `"vibe": "<id>"`. A vibe is what changes besides colour, defined once in `VIBES` in `nightcity_theme.py`: replacement typefaces (with a size factor), wording, the corner ornament drawn by `Theme.corner`, the radio dial (`DIALS` in `nightcity-radio.py`) and what the terminal panel renders (`canvas`: ASCII plugins or the GLSL shaders in `nightcity-term/shaders/<vibe>/`). Presets without the key stay Night City. The switcher writes the vibe's typefaces and wording into `theme.lua` so the Conky HUD follows.

Clair Obscur is the first: Cinzel for labels and Playfair Display for numerals, a gilt bracket in each corner, classical stations numbered I to IX after places of the Continent, and painted shaders that take the live palette as uniforms.

### The widget kit

Every widget draws its controls from `nightcity_kit.py`, so the desktop reads as one system: `kit(globals())` returns painters that read the widget's live colour roles (falling back to the theme for roles a widget does not keep).

- **Button**: one look in four states (idle .08 fill, hover .28, on .85 filled with ink text, disabled), a theme-cornered plate with a 1 px outline, Rajdhani bold caps; icons are drawn in one 1.6 px stroke (prev, next, play, pause, power, sync, up, down), never font glyphs.
- **Meter**: a thin bar on a muted track. With a pace (where an even burn would be by now) a tick marks it and anything past it turns warning (accent above 85%).
- **Arc**: a countdown or progress ring. **Pip**: status as drawn marks (success, failure, pending, live, idle).
- **Head**: the widget title with its 3 px accent bar; **label**: 8 px mono caps in muted; **rule**: secondary at .22.
- Spacing in multiples of 4 px; titles Rajdhani, numerals Orbitron, small tabular text JetBrains Mono.

### The shared layer

`Shell` draws one layer over every GTK widget after the widget itself:

- **Music pulse**: the cava bass the HUD equaliser reads lights the widget border (1.5 px stroke plus a 10 px inner glow), redrawing only the border strips.
- **Idle dimming**: after 3 minutes without input (X screensaver idle time) every widget fades to 40% over about 1.5 s and the shared frame grid (`Beat`) runs at a third of its rate; any input wakes them in about .3 s.
- **Theme wash**: a theme change does not snap. The new palette seeps down the desktop like dye: for about 2.4 s every widget is drawn in both the old and the new theme and the two are mixed through a mask whose soft front (a 620 px band with a slowly drifting edge) travels from the top of the monitor to the bottom, measured in monitor pixels so it flows from one widget into the next. Above the front a widget is already the new theme, shape and typefaces included; nothing is drawn on top, no line, no glow. Every process starts the front a fixed .35 s after theme.json was written, so they stay in step without talking. `nightcity_wash.py` holds the timing and the mask; `NIGHTCITY_NO_GLIDE=1` switches it off. The Conky HUD and calendar are not GTK and keep their restart-on-apply behaviour.

### GitHub view

GIT in the terminal header swaps the animation for a GitHub view (`nightcity-term/github_view.py`), the way THEME swaps in the picker; the choice is saved as `github` in `term.json`. One content box runs from the header's red bar (x 24) to the end of its rule (x 928) on a 4 px rhythm.

- **Stats row**: five slots on a shared grid, dividers 12 px before each value: contributions, streak, today with a moon phase against the average active day, this week with day bars, open PRs.
- **Contribution grid**: GitHub's 7 × 53 calendar and its five levels (empty, then the quartiles of active days), painted as the accent mixed into the panel ink. Squares take the preset's corners (square, round with a 3 px radius, or cut); Clair Obscur lays gilt lozenges. A building stands over each week column (week total, lit windows, a beacon on the current week); a by-weekday profile sits on the right, row for row. One authored moment: the current streak glows as embers and a spark hops through them to today, which flares on landing. The best day wears a warning-colour ring. Hovering a day lights its row and column and shows date, count and week. The grid arrives as a wave on opening, then is cached as a surface until the data or theme changes.
- **Console**: the live feed in fixed columns (CI mark, when, event, repo, ref, message, lines added/removed), empty cells shown as a muted dash, rows that expand on hover; beside it open PRs (CI, review tag, expanding titles) or hot repos over 30 days. CI marks are drawn, not glyphs.

Data comes from `gh` and its keyring login, fetched in a thread every 5 minutes while the view is open and cached in `~/.config/nightcity/github-cache.json`. Clicks open GitHub through `systemd-run`, since a browser forked from the sandboxed widget would crash. About 3.3 ms per frame at 12 fps.

Preview: `python3 nightcity-term.py --render /tmp/x.png --github --t 6 [--tab repos] [--hover day:300]`.

## Do's and Don'ts

### Do:

- Do keep all eight semantic color roles together when adding a preset.
- Do preserve the existing widget layout and controls when extending theme support.
- Do use the shared Cairo path helper for cut, round, and square panels.
- Do keep a `credit` with every linked wallpaper.
- Do preserve the darker portrait treatment behind the transparent HUD.
- Do leave GTK controls under the desktop theme unless a control skin is explicitly requested.

### Don't:

- Don’t treat the preview typography as a replacement specification for every existing widget.
- Don’t replace Cyberpunk’s per-widget original constants with the generic preset swatches.
- Don’t represent the cut-corner distance as a rounded radius.
- Don’t restart audio or the Python widgets to apply a palette.
