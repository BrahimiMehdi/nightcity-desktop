// The clip, repainted: laid in with a flat brush, glazed warm, lit like a canvas in a dark room.

// Kuwahara filter: of the four windows around a pixel, keep the mean of the calmest one.
// Edges stay crisp while everything between them flattens into dabs of paint.
vec3 brushed(vec2 fc, out float relief) {
    const int R = 3;
    vec3 mean[4];
    vec3 sq[4];
    for (int k = 0; k < 4; k++) { mean[k] = vec3(0.0); sq[k] = vec3(0.0); }
    for (int j = -R; j <= R; j++) for (int i = -R; i <= R; i++) {
        vec3 c = video(fc + vec2(i, j));
        vec3 c2 = c * c;
        if (i <= 0 && j <= 0) { mean[0] += c; sq[0] += c2; }
        if (i >= 0 && j <= 0) { mean[1] += c; sq[1] += c2; }
        if (i <= 0 && j >= 0) { mean[2] += c; sq[2] += c2; }
        if (i >= 0 && j >= 0) { mean[3] += c; sq[3] += c2; }
    }
    float n = float((R + 1) * (R + 1));
    vec3 best = vec3(0.0);
    float low = 1e9;
    for (int k = 0; k < 4; k++) {
        vec3 m = mean[k] / n;
        vec3 v = abs(sq[k] / n - m * m);
        float spread = v.r + v.g + v.b;
        if (spread < low) { low = spread; best = m; }
    }
    relief = low;
    return best;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord);
    float t = iTime;

    // the brush follows a slow, grainy wobble, so strokes do not sit on a pixel grid
    vec2 wob = (vec2(vnoise(fragCoord * 0.045), vnoise(fragCoord * 0.045 + 31.0)) - 0.5) * 2.4;
    float relief;
    vec3 col = brushed(fragCoord + wob, relief);
    col = mix(video(fragCoord), col, 0.78);                  // keep a little of the drawing under the paint
    float luma = dot(col, vec3(0.299, 0.587, 0.114));

    // impasto: light catching the ridges between dabs
    float hx = dot(video(fragCoord + wob + vec2(2.5, 0.0)) - video(fragCoord + wob - vec2(2.5, 0.0)), vec3(0.333));
    float hy = dot(video(fragCoord + wob + vec2(0.0, 2.5)) - video(fragCoord + wob - vec2(0.0, 2.5)), vec3(0.333));
    col += (hx * -0.55 + hy * 0.55) * 0.22 * (0.4 + luma);
    col *= 0.93 + 0.10 * strokes(fragCoord * 0.035, 0.6 + luma * 2.5, 4.0);

    // bloom: the brightest paint bleeds a little gold into what is next to it
    vec3 glow = vec3(0.0);
    for (int i = 0; i < 12; i++) {
        float a = float(i) * 2.399963;                       // golden-angle spiral
        vec2 o = vec2(cos(a), sin(a)) * (5.0 + 2.6 * float(i));
        vec3 s = video(fragCoord + o);
        glow += s * smoothstep(0.72, 1.0, dot(s, vec3(0.299, 0.587, 0.114)));
    }
    col += glow / 12.0 * mix(vec3(1.0), uAccent * 1.25, 0.55) * (0.30 + iLevel * 0.4);

    // an old-master glaze: shadows sink toward the ink, lights warm toward the gilt
    luma = dot(col, vec3(0.299, 0.587, 0.114));
    col = mix(col, vec3(luma), 0.12);
    col = mix(col, col * (uInk * 3.0 + 0.55), smoothstep(0.40, 0.0, luma) * 0.30);
    col = mix(col, col * (uAccent * 0.55 + 0.62), smoothstep(0.35, 0.95, luma) * 0.45);
    col = pow(col, vec3(1.04)) * 1.04;

    // a few petals between us and the picture
    vec2 wind = vec2(t * 0.09, t * 0.04);
    vec2 a = petals(p, 6.5, wind * 6.5, 4.0, 0.004);
    vec2 b = petals(p, 3.0, wind * 4.6 + 3.0, 9.0, 0.014);
    col = mix(col, mix(uSecondary, uText, step(0.70, a.y)) * (0.45 + 0.6 * luma), a.x * 0.80);
    col = mix(col, mix(uSecondary, uText, step(0.70, b.y)) * 0.55, b.x * 0.50);

    // chiaroscuro: let the corners go
    col *= 0.62 + 0.46 * pool(p, vec2(0.0, 0.02), 1.05);
    fragColor = vec4(col, 1.0);
}
