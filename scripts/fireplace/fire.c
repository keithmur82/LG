// Heat field for a fireplace loop: classic cooling-map fire (heat rises, a scrolling smooth noise cools it),
// with a fuel line under the logs, gentle sway, and flicker. Writes N frames of W x H uint8 heat to stdout.
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>

#define W 320
#define H 180
#define CH (H * 4)          // cooling map height (scrolls upward)

static float heat[H + 3][W], nxt[H + 3][W], cool[CH][W];

static uint32_t rs = 12345;
static float rnd(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return (rs & 0xffffff) / 16777216.0f; }

static void blur_cool(int passes) {
  static float t[CH][W];
  for (int p = 0; p < passes; p++) {
    for (int y = 0; y < CH; y++) for (int x = 0; x < W; x++) {
      float s = 0; for (int k = -2; k <= 2; k++) s += cool[y][(x + k + W) % W]; t[y][x] = s / 5; }
    for (int y = 0; y < CH; y++) for (int x = 0; x < W; x++) {
      float s = 0; for (int k = -2; k <= 2; k++) s += t[(y + k + CH) % CH][x]; cool[y][x] = s / 5; }
  }
}

int main(int argc, char **argv) {
  int frames = argc > 1 ? atoi(argv[1]) : 780;
  int steps = argc > 2 ? atoi(argv[2]) : 2;          // sim steps per frame: how fast flames rise
  float cscale = argc > 3 ? atof(argv[3]) : 1.0f;     // cooling strength: flame height
  for (int y = 0; y < CH; y++) for (int x = 0; x < W; x++) cool[y][x] = rnd();
  blur_cool(4);
  float lo = 1e9, hi = -1e9;
  for (int y = 0; y < CH; y++) for (int x = 0; x < W; x++) { if (cool[y][x] < lo) lo = cool[y][x]; if (cool[y][x] > hi) hi = cool[y][x]; }
  for (int y = 0; y < CH; y++) for (int x = 0; x < W; x++) {
    float v = (cool[y][x] - lo) / (hi - lo); cool[y][x] = v * v * 0.055f * cscale; }
  // fuel profile: a bed between the logs with three hot spots
  float fuel[W];
  for (int x = 0; x < W; x++) {
    float u = (float)x / W, f = 0;
    if (u > 0.16f && u < 0.84f) f = 0.55f * (1 - pow(fabs(u - 0.5f) / 0.34f, 4));
    f += 0.45f * exp(-pow((u - 0.33f) / 0.06f, 2)) + 0.55f * exp(-pow((u - 0.52f) / 0.07f, 2)) + 0.4f * exp(-pow((u - 0.69f) / 0.05f, 2));
    fuel[x] = f;
  }
  float walk[W]; for (int x = 0; x < W; x++) walk[x] = rnd();
  float off = 0, g = 0.5f, gv = 0;
  uint8_t out[H * W];
  int total = frames * steps + 200;                    // 200 warm-up steps so the first frame is already burning
  int t = 0;
  for (int f = -200 / steps; f < frames; f++) {
    for (int s = 0; s < steps; s++, t++) {
      float tt = t * 0.033f / steps;
      // overall flicker: a slow random walk around 1
      gv += (rnd() - 0.5f) * 0.02f - (g - 0.5f) * 0.01f; gv *= 0.95f; g += gv;
      float glob = 0.88f + 0.24f * g;
      for (int x = 0; x < W; x++) {
        walk[x] += (rnd() - 0.5f) * 0.35f; if (walk[x] < 0) walk[x] = 0; if (walk[x] > 1) walk[x] = 1;
      }
      for (int x = 0; x < W; x++) {
        float w = (walk[(x + W - 1) % W] + walk[x] * 2 + walk[(x + 1) % W]) / 4;
        float v = fuel[x] * glob * (0.55f + 0.9f * w);
        heat[H][x] = heat[H + 1][x] = heat[H + 2][x] = v > 1.6f ? 1.6f : v;
      }
      for (int y = 0; y < H; y++) {
        float sway = 0.45f * sinf(tt * 0.8f + y * 0.035f) + 0.3f * sinf(tt * 2.1f + y * 0.09f + 1.3f);
        sway *= (float)(H - y) / H;                    // tips sway more than the base
        for (int x = 0; x < W; x++) {
          float sx = x + sway; int x0 = (int)floorf(sx); float fx = sx - x0;
          int xa = x0 < 1 ? 1 : (x0 > W - 3 ? W - 3 : x0);
          float a = heat[y + 1][xa - 1] + heat[y + 1][xa] + heat[y + 1][xa + 1] + heat[y + 2][xa];
          float b = heat[y + 1][xa] + heat[y + 1][xa + 1] + heat[y + 1][xa + 2] + heat[y + 2][xa + 1];
          float v = (a * (1 - fx) + b * fx) * 0.25f;
          int cy = ((int)(y + off) % CH + CH) % CH;
          v -= cool[cy][x];
          nxt[y][x] = v < 0 ? 0 : v;
        }
      }
      memcpy(heat, nxt, sizeof(float) * H * W);
      off += 1.0f;                                     // the cooling map rises with the flames
    }
    if (f < 0) continue;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
      float v = heat[y][x] * 200.0f; out[y * W + x] = v > 255 ? 255 : (uint8_t)v; }
    fwrite(out, 1, sizeof out, stdout);
  }
  (void)total;
  return 0;
}
