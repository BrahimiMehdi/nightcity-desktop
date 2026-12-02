// name: GOMMAGE
// file: acte II · those who fade
// fps: 24
// A figure coming apart into petals: the dark keeps the shape, the light takes the rest.

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;
    vec2 lamp = iMouse.z > 0.5 ? centred(iMouse.xy) : vec2(-0.30 + 0.06 * sin(t * 0.21), 0.10);

    // ground of the painting: umber scumbled over black
    float ground = strokes(p * 6.0 + 3.0, 0.9, 3.5);
    vec3 col = uInk + uAccent * 0.045 * ground;

    // the light, warm at its heart and red where it dies
    float light = pool(p, lamp, 0.46);
    col += mix(uSecondary * 0.30, uAccent * 0.55 + uText * 0.25, light) * light * (0.85 + iLevel * 0.6);

    // the figure, standing against the light: a head, shoulders, a long coat
    vec2 f = p - vec2(-0.02, 0.0);
    float half_w = mix(0.150, 0.062, smoothstep(-0.50, 0.14, f.y)) * smoothstep(0.20, 0.12, f.y);
    float body = max(abs(f.x + 0.02 * sin(f.y * 7.0)) - half_w, f.y - 0.17);
    body = min(body, length(f - vec2(0.0, 0.225)) - 0.050);
    // ...eaten from the far side by a slow front of noise
    float eat = fbm(p * 5.0 + vec2(t * 0.05, -t * 0.03)) - 0.50 + (f.x - 0.105) * 2.2 + 0.07 * sin(t * 0.13);
    float figure = smoothstep(0.006, -0.006, body) * smoothstep(0.03, -0.05, eat);
    float ember = smoothstep(0.010, -0.010, body) * smoothstep(0.022, 0.0, abs(eat + 0.01));
    float rim = smoothstep(-0.030, 0.0, body) * smoothstep(0.12, -0.10, f.x);
    vec3 flesh = uInk * 0.22 + (uAccent * 0.55 + uText * 0.25) * rim * light;
    col = mix(col, flesh, figure);
    col += (uSecondary * 0.9 + uAccent * 0.5) * ember * 0.6;

    // what is taken rises: three depths of petals streaming up and away from the figure
    vec2 lift = vec2(t * 0.05, -t * 0.11);
    float from_figure = smoothstep(-0.12, 0.30, p.x + p.y * 0.25);
    for (int i = 0; i < 3; i++) {
        float k = float(i);
        float scale = 9.0 - k * 2.7;
        vec2 sway = vec2(sin(p.y * 3.0 + t * 0.4 + k) * 0.05, 0.0);
        vec2 l = petals(p + sway, scale, lift * scale * (1.0 + k * 0.35) + k * 5.3, k * 13.0 + 2.0, 0.004 + k * 0.006);
        vec3 tint = mix(uSecondary, uText, step(0.66, l.y));
        float lit = 0.30 + 0.90 * pool(p, lamp, 0.62);
        col = mix(col, tint * lit, l.x * from_figure * (0.90 - k * 0.2));
    }

    // dust in the beam
    vec2 g = fragCoord / 22.0 + vec2(sin(t * 0.1) * 0.5, t * 0.22);
    vec2 cell = floor(g), h = hash22(cell);
    float mote = smoothstep(0.11, 0.0, length(fract(g) - 0.15 - 0.7 * h)) * step(0.55, h.x)
               * (0.5 + 0.5 * sin(t * 1.3 + h.y * 40.0));
    col += (uAccent + uText * 0.4) * mote * light * 0.55;

    col *= 0.22 + 1.0 * pool(p, lamp * 0.5, 1.0);
    fragColor = vec4(col, 1.0);
}
