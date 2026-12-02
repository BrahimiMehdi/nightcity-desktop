// name: PETALS
// file: red and white, on the wind
// fps: 24
// Nothing but petals crossing a pool of light. Shown when the mode's video folder is empty.

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;
    vec2 lamp = iMouse.z > 0.5 ? centred(iMouse.xy) : vec2(-0.20 + 0.10 * sin(t * 0.11), 0.06);
    float light = pool(p, lamp, 0.55);

    vec3 col = uInk + uAccent * 0.04 * strokes(p * 6.0 + 3.0, 0.9, 3.5);
    col += (uAccent * 0.30 + uSecondary * 0.10) * light * (0.9 + iLevel * 0.5);

    // three depths: far ones small and sharp, near ones large and soft
    vec2 wind = vec2(t * 0.10, t * 0.045);
    for (int i = 0; i < 3; i++) {
        float k = float(i);
        float scale = 8.5 - k * 2.6;
        vec2 sway = vec2(0.0, sin(p.x * 3.0 + t * 0.4 + k) * 0.04);
        vec2 l = petals(p + sway, scale, wind * scale * (1.0 + k * 0.4) + k * 5.3, k * 13.0 + 2.0, 0.004 + k * 0.006);
        vec3 tint = mix(uSecondary, uText, step(0.66, l.y));
        col = mix(col, tint * (0.30 + 0.85 * pool(p, lamp, 0.75)), l.x * (0.92 - k * 0.18));
    }
    col *= 0.25 + 1.0 * pool(p, lamp * 0.5, 1.0);
    fragColor = vec4(col, 1.0);
}
