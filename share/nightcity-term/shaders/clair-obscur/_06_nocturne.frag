// name: NOCTURNE
// file: opus 33 · for strings
// fps: 24
// Five gilt lines, a stave bowed by whatever is playing. Silent, it breathes on its own.

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 p = centred(fragCoord);
    float t = iTime;

    float wash = strokes(p * 5.0, 0.2, 4.0);
    vec3 col = uInk + uSecondary * 0.035 * wash;
    float light = pool(p, vec2(-0.05, 0.0), 0.75);
    col += uSecondary * 0.10 * light;

    // the spectrum under this column of the picture, low notes to the left
    float fx = clamp(uv.x, 0.0, 0.999) * 11.0;
    int bi = int(floor(fx));
    float band = mix(iBands[bi], iBands[min(bi + 1, 11)], smoothstep(0.0, 1.0, fract(fx)));
    float swell = 0.030 + band * 0.16 + iBass * 0.03;
    float taper = smoothstep(0.0, 0.16, uv.x) * smoothstep(1.0, 0.84, uv.x);

    float ink = 0.0, bloom = 0.0;
    for (int i = 0; i < 5; i++) {
        float k = float(i) - 2.0;
        float ph = t * (0.32 + 0.03 * k) + k * 0.55;
        float y = k * 0.058
                + taper * swell * (sin(p.x * 3.1 + ph) + 0.5 * sin(p.x * 7.3 - ph * 1.7 + k))
                + taper * 0.020 * (fbm(vec2(p.x * 2.0 + t * 0.1, k * 3.0)) - 0.5);
        float d = abs(p.y - y);
        float width = 0.0016 + 0.0022 * (0.5 + 0.5 * sin(p.x * 4.0 + ph * 2.0));   // the pressure of the bow
        ink = max(ink, smoothstep(width + 0.0018, width, d));
        bloom += exp(-d * 46.0) * (0.25 + band * 1.3);
        // a note carried along each line
        float nx = fract(t * (0.035 + 0.008 * float(i)) + hash11(float(i) + 4.0)) * 2.4 - 1.2;
        float head = length(vec2((p.x - nx) * 0.8, p.y - y)) - 0.011;
        ink = max(ink, smoothstep(0.003, 0.0, head) * taper);
        bloom += exp(-max(head, 0.0) * 70.0) * 0.5 * taper;
    }
    col += uAccent * bloom * 0.26;
    col = mix(col, uAccent * 1.05 + uText * 0.30, ink * (0.35 + 0.65 * taper));

    // rosin in the air
    vec2 g = fragCoord / 26.0 + vec2(t * 0.15, -t * 0.08);
    vec2 h = hash22(floor(g));
    float mote = smoothstep(0.10, 0.0, length(fract(g) - 0.15 - 0.7 * h)) * step(0.6, h.x)
               * (0.5 + 0.5 * sin(t + h.y * 30.0));
    col += uAccent * mote * 0.30 * light;

    // petals crossing the stave
    vec2 l = petals(p, 5.0, vec2(t * 0.25, t * 0.10), 21.0, 0.008);
    col = mix(col, mix(uSecondary, uText, step(0.7, l.y)) * (0.35 + 0.65 * light), l.x * 0.7);

    col *= 0.30 + 0.95 * pool(p, vec2(0.0), 1.05);
    fragColor = vec4(col, 1.0);
}
