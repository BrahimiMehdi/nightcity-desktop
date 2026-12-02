// name: CLAIR-OBSCUR
// file: étude · drapery by candlelight
// fps: 24
// Heavy cloth in a dark room and one flame. Move the pointer over the canvas to carry the candle.

float cloth(vec2 p, float t) {
    // long folds hanging from the top, gathered toward one side, breathing a little
    float gather = 0.30 * sin(p.y * 0.9 + 0.6) + 0.22 * fbm(vec2(p.x * 0.5, p.y * 0.35) + vec2(0.0, t * 0.02));
    float x = p.x + gather + 0.05 * sin(t * 0.25 + p.y);
    float a = sin(x * 6.0);
    float b = sin(x * 13.0 + 1.7 + 0.8 * sin(p.y * 1.1));
    float sag = sin(p.y * 4.5 + 2.5 * sin(x * 2.0) + t * 0.08);       // soft cross-wise swags
    return pow(0.5 + 0.5 * a, 1.4) * 0.62 + (0.5 + 0.5 * b) * 0.16 + (0.5 + 0.5 * sag) * 0.10
         + 0.03 * fbm(p * 2.5);
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;
    vec2 q = p * 2.2;
    float h = cloth(q, t);
    vec2 e = vec2(0.006, 0.0);
    vec3 n = normalize(vec3((h - cloth(q + e.xy, t)) / e.x, (h - cloth(q + e.yx, t)) / e.x, 1.1));

    // the candle: a wandering flame, or the pointer
    float flick = 0.90 + 0.06 * sin(t * 9.0) + 0.04 * sin(t * 23.0 + 1.3) + iLevel * 0.35;
    vec2 flame = iMouse.z > 0.5 ? centred(iMouse.xy)
                                : vec2(-0.42 + 0.20 * sin(t * 0.17), 0.10 + 0.07 * sin(t * 0.23 + 1.0));
    vec3 lp = vec3(flame, 0.30);
    vec3 pos = vec3(p, h * 0.10);
    vec3 l = lp - pos;
    float dist = length(l);
    l /= dist;
    float fall = flick / (1.0 + 3.2 * dist * dist);
    float diff = clamp(dot(n, l), 0.0, 1.0);
    float sheen = pow(clamp(dot(reflect(-l, n), vec3(0.0, 0.0, 1.0)), 0.0, 1.0), 14.0);

    // velvet: the pigment only shows where the light reaches it
    vec3 warm = uAccent * 0.75 + uText * 0.35;
    vec3 velvet = mix(uSecondary * 0.85, uSecondary * 0.35 + uInk, smoothstep(0.75, 0.15, h));
    vec3 col = uInk * 0.55;
    col += velvet * warm * diff * fall * 2.2;
    col += warm * sheen * fall * 0.9 * smoothstep(0.35, 0.9, h);
    col += uSecondary * 0.05 * h;                                   // a little bounce in the shadow
    col *= 0.86 + 0.14 * strokes(q * 9.0, 1.1 + h, 5.0);

    // the flame itself and its bloom
    vec2 d = p - flame;
    float core = smoothstep(0.022, 0.0, length(d * vec2(1.0, 0.55) - vec2(0.0, 0.006)));
    col += warm * core * 1.6 + uAccent * 0.20 * flick * exp(-length(d) * 9.0);
    fragColor = vec4(col, 1.0);
}
