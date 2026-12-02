# Terminal canvas — shader contract

A mode's video clips (`VIBES[...]['videos']`, see `video_canvas.py`) come first in the panel; the
shaders here follow them, and are all there is when the clip folder is empty. For Clair Obscur only
`01_petals.frag` is active: the six scenes from the first attempt are kept as `_*.frag` (hidden).

Presets whose vibe has `canvas: 'shader'` (see `VIBES` in `nightcity-theme/nightcity_theme.py`)
replace the ASCII animations with the fragment shaders in `shaders/<vibe>/*.frag`, loaded in
filename order (`01_monolith.frag`, `02_gommage.frag`, ...; a leading `_` hides a file).
The header arrows, the mouse wheel, AUTO, BG and THEME work exactly as they do for the ASCII set.

```glsl
// name: THE MONOLITH          header title
// file: acte I · le nombre    italic sub-label
// fps: 30                     optional, 10-60

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);          // origin in the middle, y up, short side -0.5..0.5
    fragColor = vec4(uAccent * pool(p, vec2(0.0), 0.5), 1.0);
}
```

Shadertoy shaders mostly paste in as they are (`iTime`, `iResolution`, `iMouse.xy`); there are no
`iChannel` textures. The file is compiled as GLSL 3.30 after `common.glsl`.

| uniform | meaning |
|----|----|
| `iTime` | seconds since this shader was selected |
| `iResolution.xy` | canvas size in pixels (924 x 486 on the real widget) |
| `iMouse` | `xy` pointer in pixels, y up; `z` is 1 while the pointer is over the canvas |
| `uAccent` `uSecondary` `uInk` `uText` `uMuted` `uWarn` | the live theme colours: paint with these, never with literals, so the picture follows the preset |
| `iLevel` `iBass` `iTreble` `iBands[12]` | 0..1, the cava spectrum the HUD equaliser reads; all zero in silence |
| `uBase` | panel opacity (0 when BG is off) |

`common.glsl` gives every shader `hash11/12/22`, `vnoise`, `fbm`, `rot`, `centred`, `weave`,
`strokes` (brush marks), `pool` (a chiaroscuro pool of light), `petal` and `petals`.

The host finishes each frame itself: canvas weave, a little grain, a soft fade into the panel at
the edges, and alpha (dark paint takes the panel's opacity, light paint is opaque). So return plain
colour and leave `fragColor.a` alone.

Style for Clair Obscur: mostly dark, one source of light, gilt and lake red, slow. Keep it cheap:
a handful of `fbm` calls per pixel is fine, raymarching loops are not what this panel is for.

Preview one frame (uses the GPU, no window is shown):

    NIGHTCITY_THEME_FILE=~/.config/nightcity/themes/clair-obscur.json \
        python3 ../nightcity-term.py --render /tmp/x.png --anim N --t 9

A shader that fails to compile shows the driver's error in the panel (line numbers are those of
the `.frag` file); the other shaders keep working. Without a usable GL context the panel falls
back to the ASCII animations.
