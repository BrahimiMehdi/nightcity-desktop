// name: LUMIÈRE
// file: nocturne · the last city
// fps: 24
// The harbour city at night under its broken tower, lamps doubled in the water.

float tower(vec2 p) {
    // an iron spire flaring into its feet, wrenched to one side near the top
    float y = clamp(p.y / 0.62, 0.0, 1.0);
    float bend = 0.16 * smoothstep(0.50, 1.0, y) * smoothstep(0.50, 1.0, y);
    float half_w = 0.007 + 0.15 * pow(1.0 - y, 2.7);
    float d = abs(p.x - bend) - half_w;
    d = max(d, p.y - 0.62);
    float arch = length(vec2(p.x, p.y * 1.5)) - 0.062;              // the arch between the feet
    return max(d, -arch);
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;
    float quay = -0.20;
    vec2 base = vec2(-0.28, quay);
    bool water = p.y < quay;
    vec2 s = water ? vec2(p.x + (vnoise(vec2(p.y * 70.0, t * 0.7)) - 0.5) * 0.008, 2.0 * quay - p.y) : p;

    // night sky, brushed, with a low glow behind the roofs
    float cloud = fbm(s * vec2(1.4, 3.0) + vec2(t * 0.01, 0.0));
    vec3 col = mix(uInk * 0.8, uInk + uSecondary * 0.10, smoothstep(0.35, 0.8, cloud));
    col += uAccent * 0.30 * exp(-(s.y - quay) * 5.5) * (0.6 + 0.4 * cloud);
    col += (uAccent * 0.30 + uText * 0.10) * pool(s, base + vec2(0.06, 0.34), 0.34);
    vec2 sc = floor(s * 34.0), sh = hash22(sc);
    float star = smoothstep(0.07, 0.0, length(fract(s * 34.0) - 0.15 - 0.7 * sh)) * step(0.72, sh.x)
               * smoothstep(0.02, 0.30, s.y) * (0.5 + 0.5 * sin(t * (1.0 + sh.y * 2.0) + sh.x * 30.0));
    col += uText * star * 0.8 * smoothstep(0.80, 0.40, cloud);

    // fragments of the old world hanging in the air
    for (int i = 0; i < 5; i++) {
        float k = float(i);
        vec2 c = vec2(0.10 + 0.17 * k + 0.02 * sin(t * 0.1 + k), 0.20 + 0.10 * hash11(k + 2.0) + 0.012 * sin(t * 0.3 + k * 2.0));
        vec2 r = rot(k * 1.3 + t * 0.03) * (s - c);
        float rock = max(abs(r.x) * (1.2 + 0.5 * hash11(k)) + abs(r.y), abs(r.y) * 1.8) - (0.012 + 0.016 * hash11(k + 9.0));
        col = mix(col, uInk * 0.45 + uAccent * 0.07, smoothstep(0.003, -0.003, rock));
    }

    // the tower
    float tw = tower(s - base);
    float lattice = smoothstep(0.75, 1.0, abs(sin((s.x + s.y) * 150.0)) * abs(sin((s.x - s.y) * 150.0)) + 0.55);
    col = mix(col, uInk * 0.30 + uAccent * 0.05 * lattice, smoothstep(0.003, -0.003, tw));
    col += uAccent * 0.12 * exp(-max(tw, 0.0) * 55.0) * (0.7 + 0.3 * sin(t * 0.5));

    // roofs: mansards and chimneys in two ranks, windows lit one by one
    for (int i = 0; i < 2; i++) {
        float k = float(i);
        float bw = 0.055 + 0.03 * k;
        float bx = floor(s.x / bw + k * 0.37);
        vec2 hr = hash22(vec2(bx, k * 9.0));
        float roof = quay + 0.045 + 0.10 * hr.x * (1.0 - 0.45 * k) + 0.035 * (1.0 - k);
        float lx = fract(s.x / bw + k * 0.37);
        roof += 0.022 * smoothstep(0.0, 0.18, lx) * smoothstep(1.0, 0.82, lx);           // mansard shoulders
        roof += 0.030 * step(0.74, lx) * step(lx, 0.84) * step(0.5, hr.y);                 // a chimney
        float house = smoothstep(0.002, -0.002, s.y - roof);
        vec3 wall = uInk * (0.42 + 0.20 * k);
        vec2 wc = vec2(floor(lx * 4.0), floor((s.y - quay) / 0.017));
        vec2 wf = vec2(fract(lx * 4.0), fract((s.y - quay) / 0.017));
        float on = step(0.66, hash12(wc + vec2(bx * 3.1, k * 5.0)))
                 * (0.75 + 0.25 * sin(t * 0.4 + hash12(wc + bx) * 20.0));
        float pane = step(0.30, wf.x) * step(wf.x, 0.70) * step(0.25, wf.y) * step(wf.y, 0.75)
                   * step(s.y, roof - 0.022) * step(quay + 0.006, s.y);
        wall += (uAccent * 0.9 + uWarn * 0.3) * on * pane * (0.55 + 0.45 * k);
        col = mix(col, wall, house);
    }

    // quay lamps
    float lampx = (fract(s.x / 0.16 + 0.5) - 0.5) * 0.16;
    vec2 ld = vec2(lampx, s.y - (quay + 0.022));
    col += (uAccent + uText * 0.4) * (0.006 / (dot(ld, ld) * 34.0 + 0.004)) * 0.34;

    if (water) {
        // the reflection, darker and dragged into horizontal strokes
        float depth = quay - p.y;
        float streak = strokes(vec2(p.x * 4.0 + t * 0.02, p.y * 80.0), 0.0, 6.0);
        col *= (0.50 + 0.45 * streak) * smoothstep(0.42, 0.0, depth);
        col += uInk * 0.5 + uSecondary * 0.025 * streak;
    }
    col = mix(col, uInk * 0.3, smoothstep(0.003, 0.0, abs(p.y - quay)) * 0.8);

    // river mist
    float mist = fbm(vec2(p.x * 2.0 - t * 0.02, p.y * 9.0 + 2.0)) * smoothstep(0.13, 0.0, abs(p.y - quay + 0.01));
    col += (uText * 0.16 + uAccent * 0.08) * mist;

    col *= 0.35 + 0.90 * pool(p, vec2(-0.18, -0.02), 1.0);
    fragColor = vec4(col, 1.0);
}
