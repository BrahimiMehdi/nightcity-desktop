// name: THE MONOLITH
// file: acte I · le nombre
// fps: 24
// The Paintress's monolith across the water, its number burning, petals on the wind.

float three(vec2 p) {
    // a "3": two bowls open to the left, hooked at the top and the bottom
    p.y = abs(p.y) - 0.5;
    float ring = abs(length(p) - 0.5);
    float keep = max(smoothstep(-0.30, -0.05, p.x), smoothstep(0.15, 0.32, p.y));
    return ring + (1.0 - keep) * 0.8;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;
    float horizon = -0.16;
    vec2 mono = vec2(0.34, horizon);
    float beat = 0.75 + 0.25 * sin(t * 0.6) + iBass * 0.8;

    // sky: slow painted cloud, lit from behind the stone
    vec2 w = p * vec2(1.6, 3.2) + vec2(t * 0.012, 0.0);
    float cloud = fbm(w + 1.7 * vec2(fbm(w * 1.3 + t * 0.02), fbm(w * 1.3 - 4.0)));
    float brush = strokes(p * 9.0, 0.25 + cloud, 3.0);
    vec3 sky = mix(uInk, uInk + uSecondary * 0.20, smoothstep(0.25, 0.85, cloud) * (0.5 + 0.5 * brush));
    float halo = pool(p, mono + vec2(0.0, 0.34), 0.42);
    sky += uAccent * halo * (0.30 + 0.25 * cloud) * beat;
    sky += uText * 0.10 * pow(halo, 3.0);

    // the stone: a tall slab tapering upward, rough along its edges
    float y01 = clamp((p.y - horizon) / 0.56, 0.0, 1.0);
    float half_w = mix(0.105, 0.070, y01) + (vnoise(vec2(p.y * 38.0, 2.0)) - 0.5) * 0.006;
    float slab = smoothstep(0.004, -0.004, abs(p.x - mono.x) - half_w)
               * smoothstep(0.004, -0.004, p.y - (horizon + 0.56 + 0.012 * vnoise(vec2(p.x * 60.0, 5.0))));
    float rim = smoothstep(0.022, 0.0, abs(abs(p.x - mono.x) - half_w));
    vec3 stone = uInk * 0.55 + uAccent * 0.05 * strokes(p * 30.0, 1.57, 4.0) + uAccent * rim * 0.22 * beat;

    // the number
    vec2 n = (p - (mono + vec2(0.0, 0.40))) / 0.046;
    float d = min(three(n + vec2(0.62, 0.0)), three(n - vec2(0.62, 0.0)));
    float digit = smoothstep(0.15, 0.06, d);
    float glow = exp(-d * 2.6);
    stone += (uAccent * 1.5 + uText * 0.5) * digit * beat + uAccent * glow * 0.55 * beat;

    vec3 col = mix(sky, stone, slab);
    col += uAccent * glow * 0.10 * (1.0 - slab) * beat;

    // the far shore
    float shore = horizon + 0.018 * fbm(vec2(p.x * 5.0, 1.0)) + 0.012;
    col = mix(col, uInk * 0.5, smoothstep(0.003, -0.003, p.y - shore) * (1.0 - slab));

    // the sea: everything above, drawn out and broken into horizontal strokes
    if (p.y < horizon) {
        float depth = (horizon - p.y);
        vec2 r = vec2(p.x + (vnoise(vec2(p.y * 90.0, t * 0.5)) - 0.5) * 0.05 * (0.3 + depth * 4.0), horizon + depth);
        float streak = strokes(vec2(p.x * 3.0 + t * 0.03, p.y * 60.0), 0.0, 5.0);
        float path = exp(-abs(r.x - mono.x) * (7.0 - depth * 6.0)) * (0.35 + 0.65 * streak);
        vec3 sea = uInk * 0.7 + uSecondary * 0.05 * streak;
        sea += uAccent * path * 0.42 * beat * smoothstep(0.42, 0.0, depth);
        sea += uText * 0.20 * pow(path, 4.0) * streak;
        col = mix(sea, col, smoothstep(-0.004, 0.0, p.y - horizon));
    }

    // petals: far ones small and sharp, near ones large and soft
    vec2 wind = vec2(t * 0.11, t * 0.035);
    vec2 a = petals(p, 7.0, wind * 7.0, 1.0, 0.004);
    vec2 b = petals(p, 3.4, wind * 5.5 + 3.0, 7.0, 0.012);
    vec3 pa = mix(uSecondary, uText, step(0.72, a.y));
    vec3 pb = mix(uSecondary, uText, step(0.72, b.y));
    col = mix(col, pa * (0.45 + 0.55 * halo), a.x * 0.85);
    col = mix(col, pb * 0.8, b.x * 0.55);

    // one pool of light, the rest left to the dark
    col *= 0.30 + 0.95 * pool(p, mono + vec2(-0.10, 0.20), 0.95);
    fragColor = vec4(col, 1.0);
}
