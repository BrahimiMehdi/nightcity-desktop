// name: CHROMA
// file: étude · oil and gilt
// fps: 24
// Wet oil paint folding into itself, veined with gold leaf. It thickens with the music.

float body(vec2 p, float t) {
    vec2 q = vec2(fbm(p + vec2(0.0, t * 0.05)), fbm(p + vec2(5.2, 1.3) - t * 0.04));
    vec2 r = vec2(fbm(p + 3.2 * q + vec2(1.7, 9.2) + t * 0.03), fbm(p + 3.2 * q + vec2(8.3, 2.8) - t * 0.025));
    return fbm(p + 2.6 * r);
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 p = centred(fragCoord) * 2.1;
    float t = iTime + iBass * 1.5;
    float h = body(p, t);
    // the surface of the paint: slope from neighbouring samples, lit from the upper left
    vec2 e = vec2(0.012, 0.0);
    vec3 n = normalize(vec3(h - body(p + e.xy, t), h - body(p + e.yx, t), 0.030));
    vec3 l = normalize(vec3(-0.5, 0.6, 0.62));
    float diff = clamp(dot(n, l), 0.0, 1.0);
    float spec = pow(clamp(dot(reflect(-l, n), vec3(0.0, 0.0, 1.0)), 0.0, 1.0), 26.0);

    // pigment: black, lake red, ochre, a touch of lead white on the ridges
    vec3 col = mix(uInk * 0.6, uSecondary * 0.42, smoothstep(0.28, 0.50, h));
    col = mix(col, uInk * 0.9, smoothstep(0.46, 0.56, h) * 0.75);
    col = mix(col, uAccent * 0.80, smoothstep(0.55, 0.70, h));
    col = mix(col, uText, smoothstep(0.74, 0.86, h) * 0.75);
    col *= 0.30 + 0.95 * diff;

    // gold leaf where two colours meet, catching the light as the paint moves
    float vein = smoothstep(0.012, 0.0, abs(h - 0.535)) + 0.6 * smoothstep(0.008, 0.0, abs(h - 0.40));
    float leaf = 0.55 + 0.45 * vnoise(fragCoord * 0.35);
    col += uAccent * vein * leaf * (0.75 + 1.4 * spec + iTreble);
    col += (uText * 0.7 + uAccent * 0.3) * spec * 0.55;

    col *= 0.90 + 0.10 * strokes(p * 14.0, h * 6.0, 4.0);
    col *= 0.25 + 1.0 * pool(centred(fragCoord), vec2(-0.25, 0.12), 0.95);
    fragColor = vec4(col, 1.0);
}
