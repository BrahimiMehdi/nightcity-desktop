# Making themes

A theme is one JSON file. It holds everything: colours, panel shape, opacity, the mode, and the
wallpapers (as a file on your disk or a link). Your themes live in `~/.config/nightcity/themes/`;
every `.json` file there shows up in the THEME picker.

The easy way is the **Theme Studio**: click the last card in the THEME picker (**Create theme**),
open *Night City Theme Studio* from your app menu, or run `nightcity theme studio`. Pick colours,
shape and a wallpaper, watch the preview, then **Save & apply**.

## The file

```json
{
  "id": "midnight-mint",
  "name": "Midnight Mint",
  "description": "Mint neon on a deep navy night.",

  "accent":      "#4dffc3",
  "secondary":   "#7aa2ff",
  "background":  "#0b1020",
  "text":        "#e8f1ff",
  "muted":       "#7d8aa6",
  "warning":     "#ffcf6b",
  "active_fill": "#123a3a",
  "hover_fill":  "#141b2e",

  "corners": "round",
  "radius": 14,
  "opacity": 0.9,
  "vibe": "nightcity",

  "auto_wallpaper": true,
  "wallpapers": {
    "portrait":  { "file": "~/Pictures/tall-city.jpg", "brightness": 0.7, "scrim": 0.5 },
    "landscape": { "url": "https://example.org/wide-city.jpg", "centering": [0.5, 0.4] }
  }
}
```

| Key | What it does |
| --- | --- |
| `id` | File-safe name (`a-z`, `0-9`, `-`). The file is `themes/<id>.json`. |
| `name`, `description` | Shown in the picker. |
| `accent` | Titles, active buttons, the strongest highlight. |
| `secondary` | Outlines, bars, supporting highlights. |
| `background` | The panel surface. |
| `text` / `muted` | Readable text / labels and inactive parts. |
| `warning` | Warm highlights and alerts. |
| `active_fill` / `hover_fill` | Pressed and hovered surfaces (the Studio can derive them). |
| `corners` | `cut` (diagonal corners), `round` or `square`. |
| `radius` | Corner radius for `round`, 0–48. |
| `opacity` | Panel background opacity, 0–1 (0.3 is very see-through). |
| `vibe` | Optional. `nightcity` or `clair-obscur`: the *mode* (typefaces, wording, what the terminal shows). Leave it out and the theme keeps whatever mode is active. |
| `auto_wallpaper` | `true` to set the theme's wallpapers when it is applied. |
| `wallpapers` | Optional. `portrait` is used on screens taller than wide, `landscape` on the others. One of the two is enough: it is used everywhere. |

Each wallpaper entry has **either** `file` (a path; `~` works) **or** `url` (downloaded once into
`~/.cache/nightcity/wallpapers/src/`), plus optional tuning:

- `brightness`: multiply the image's brightness (0.3–1.2). Tall screens carry the HUD's text, so ~0.7 reads best.
- `centering`: `[x, y]`, 0–1, which part of the image to keep when it is cropped to the screen.
- `scrim`: 0–1, fades the top of a portrait image into the theme background behind the HUD.
- `credit`: free-form (`page`, `author`, `license`) so people know where an image comes from.

All eight colours must be `#rrggbb`. A file that does not validate is skipped by the picker
(nothing breaks), and `nightcity theme import FILE` tells you what is wrong.

## Sharing

- `nightcity theme export midnight-mint ~/midnight-mint.json` writes one theme to a file.
- `nightcity theme import ~/Downloads/someones-theme.json` adds a theme someone shared.
- `nightcity config export ~/my-setup.json` saves your **whole setup** in one file: every theme,
  the active theme, the widget layout (which widgets, sizes, monitor) and the widget settings.
  `nightcity config import ~/my-setup.json` restores it on another machine.

Use links (`url`) for wallpapers in themes you share, so they work on other machines. Only link
images you are allowed to use.
