// Shared by every shader: the host's uniforms plus noise and paint helpers.
uniform float iTime;
uniform vec3 iResolution;
uniform vec3 iMouse;
uniform vec3 uAccent, uSecondary, uInk, uText, uMuted, uWarn;
uniform float uBase, iLevel, iBass, iTreble;
uniform float iBands[12];
uniform sampler2D iChannel0;      // the clip, for film shaders
uniform vec4 iVideo;              // xy = frame size in pixels, zw = offset of the canvas inside it

#define PI 3.14159265
#define TAU 6.2831853

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float hash11(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float hash12(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
vec2 hash22(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    q += dot(q, q.yzx + 33.33);
    return fract((q.xx + q.yz) * q.zy);
}
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash12(i), hash12(i + vec2(1, 0)), f.x),
               mix(hash12(i + vec2(0, 1)), hash12(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 5; i++) { v += a * vnoise(p); p = rot(0.5) * p * 2.03 + 11.7; a *= 0.5; }
    return v;
}
// The clip's colour under a canvas pixel (fc is y-up, like fragCoord).
vec3 video(vec2 fc) {
    vec2 px = vec2(fc.x + iVideo.z, iResolution.y - fc.y + iVideo.w);
    return texture(iChannel0, px / iVideo.xy).rgb;
}
// Picture coordinates: origin in the middle, y up, the short side spans -0.5..0.5.
vec2 centred(vec2 fc) { return (fc - 0.5 * iResolution.xy) / iResolution.y; }
// Linen under the paint, in pixels.
float weave(vec2 fc) {
    float w = sin(fc.x * 1.9) * sin(fc.y * 1.9);
    return 0.5 + 0.5 * w * (0.6 + 0.4 * vnoise(fc * 0.08));
}
// Brush marks: noise drawn out along one direction, 0..1.
float strokes(vec2 p, float angle, float len) {
    vec2 q = rot(angle) * p;
    return fbm(vec2(q.x / len, q.y * len));
}
// Chiaroscuro falloff: 1 in the pool of light, 0 in the dark around it.
float pool(vec2 p, vec2 centre, float radius) {
    float d = length(p - centre) / radius;
    return 1.0 / (1.0 + d * d * d * 2.2);
}
// One tumbling petal in the unit cell around the origin; returns coverage 0..1.
float petal(vec2 p, float turn, float tumble, float size, float blur) {
    p = rot(turn) * p;
    p.x /= max(0.18, abs(cos(tumble)));          // edge-on when it flips
    p.y += 0.35 * p.x * p.x / size;              // a slight curl
    float d = length(p * vec2(1.0, 1.9)) - size;
    return smoothstep(blur, -blur, d);
}
// A drifting layer of petals. `scale` cells across the short side; returns (coverage, tint 0..1).
vec2 petals(vec2 p, float scale, vec2 drift, float seed, float blur) {
    p = p * scale + drift;
    vec2 id = floor(p), f = fract(p) - 0.5;
    vec2 best = vec2(0.0);
    for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
        vec2 o = vec2(i, j), c = id + o;
        vec2 h = hash22(c + seed);
        if (h.x > 0.42) continue;                // sparse: most cells stay empty
        vec2 q = f - o - (h - 0.5) * 0.7;
        float a = petal(q, h.y * TAU + iTime * (0.3 + h.x), iTime * (0.7 + h.y * 1.3) + h.x * 9.0,
                        0.10 + 0.07 * h.y, blur * scale);
        if (a > best.x) best = vec2(a, hash12(c + seed + 3.1));
    }
    return best;
}
