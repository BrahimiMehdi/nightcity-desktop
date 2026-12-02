# Night City desktop widgets

Animated, themeable desktop widgets for **Linux Mint / Cinnamon on X11**: a cyberpunk HUD, an
ASCII-art terminal with a GitHub view, a radio, a music deck, an AI usage meter, and 30+ themes
you can switch live, or make yourself in the built-in Theme Studio.

![The widgets in the Cyberpunk theme](docs/screenshots/hero.png)

## What you get

- **Terminal**: animated ASCII scenes, painted GLSL shaders in Clair Obscur mode, and a
  **GitHub view** (GIT button): your contribution graph with your streak as embers, a live feed
  of pushes, PRs and CI, open pull requests and your busiest repos.
- **Radio**: internet stations plus your own music folders, with a live equaliser.
- **Music deck**: whatever is playing (MPRIS: the radio, Spotify, browsers…), a generated cover
  when a track has none, a spectrum and a loudness trace of the song.
- **AI Link**: Claude Code and Codex usage against an even pace, if you use them.
- **HUD** (Conky): clock, weather, CPU/GPU, network, audio visualiser, calendar.
- **Themes**: 32 presets, live switching (the new palette washes down the desktop), wallpapers
  fitted to every monitor, two *modes* (Night City and the painterly Clair Obscur).
- **Theme Studio**: make your own theme: colours, corners, opacity, mode and wallpaper, with a
  live preview. Themes are plain JSON files you can share.
- Widgets move, resize, minimise to pills and follow your monitor layout (right-click any widget).
  They dim when you are away, and their corner glows softly with the music.

| Themes and modes | Theme Studio |
| --- | --- |
| ![Sakura and Clair Obscur](docs/screenshots/themes-strip.png) | ![Theme Studio](docs/screenshots/studio.png) |

## Requirements

- Linux Mint (Cinnamon) or another Debian/Ubuntu-based distro with Cinnamon, on **X11**.
  Other X11 desktops run the widgets, but wallpaper and desktop theming are Cinnamon-only.
  Wayland is not supported.
- Python 3 with GTK 3 (PyGObject), cairo, numpy and Pillow; GStreamer for the radio; Conky for
  the HUD; cava for the visualiser. `./install.sh --deps` installs all of these with apt.
- Optional: `gh` (GitHub view), `ddcutil` (monitor brightness sliders), `ffmpeg` (video clips),
  an NVIDIA GPU for the GPU readout.

## Install

```sh
git clone https://github.com/BrahimiMehdi/nightcity-desktop.git
cd nightcity-desktop
./install.sh --deps
```

That installs everything for your user (no system files except the apt packages), adds the
themes, applies the Cyberpunk theme and starts the widgets. They start again at every login.
Run `./install.sh` again to update; your settings and your own themes are kept.

Options: `--with-dock` (the "Neon Tabs" dock), `--with-ghostty` (recolour Ghostty with the
theme), `--with-led` (MSI Mystic Light RGB), `--fetch` (download all wallpapers now, ~150 MB),
`--no-start`. Check everything with `nightcity doctor`.

For the GitHub view run `gh auth login` once. The AI meter reads the local logins of Claude Code
(`~/.claude`) and Codex (`~/.codex`) if you have them; nothing else is sent anywhere.

## Use

- **Right-click any widget**: minimise, size, which widgets are on, which monitor, music glow.
- **THEME** (terminal header): pick a theme; the last card opens the **Theme Studio**.
- **GIT** (terminal header): the GitHub view. Hover a day, click anything to open it on GitHub.
- From a terminal:

```sh
nightcity theme list                 # installed themes
nightcity theme apply sakura         # switch
nightcity theme mode clair-obscur    # change the mode, keep the colours
nightcity theme studio               # make your own
nightcity widgets off radio          # turn a widget off (on/min/restore/scale/monitor…)
nightcity config export setup.json   # your whole setup in one file
nightcity restart | stop | status
```

Theme files and sharing: see **[docs/THEMES.md](docs/THEMES.md)**. Design notes for people
reading the code: `share/nightcity-theme/DESIGN.md`. Each widget is a single Python file in
`share/`; the terminal's ASCII scenes and shaders are plugins (`share/nightcity-term/anims/`,
`shaders/`) with their own README.

## Uninstall

```sh
./uninstall.sh           # keeps your settings and themes
./uninstall.sh --purge   # removes them too
```

## About this project

This is open code: use it, change it, make your own thing out of it (MIT licence). It is shared
as is. **Issues and pull requests are not accepted**; fork it instead.

Fan project, not affiliated with CD PROJEKT RED, Sandfall Interactive or any game, film or
studio whose names inspire the themes. Wallpapers are **not** included: themes link to them and
your machine downloads them; they belong to their artists, credited in each theme file. The
bundled fonts are under the SIL Open Font License (`fonts/OFL.txt`).
