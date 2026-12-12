"""Composes the fireplace loop: brick back wall lit by the fire, flames (from fire.c's heat field), three logs,
a glowing ember bed, rising sparks and a vignette. Seamless: the last second crossfades into the first.

    gcc -O3 -march=native -ffast-math -o fire fire.c -lm      # the flame simulation, run from this folder
    python3 compose.py stills 30 200 400      # a few frames as PNGs, to look at
    python3 compose.py video ../../media/fireplace.mp4         # the whole loop (and fireplace.jpg beside it)

Needs OpenCV, cairocffi and ffmpeg. Everything is drawn here: no outside footage.
"""
import math, random, subprocess, sys
import numpy as np, cv2, cairocffi as cairo

OW, OH = 1280, 720
FPS, LOOP_S, FADE_S = 30, 24, 2
L, F = FPS * LOOP_S, FPS * FADE_S
N = L + F
SW, SH = 320, 180
STEPS, COOL = 2, 0.78
rng = random.Random(7)


def surface_to_bgra(s):
    a = np.frombuffer(s.get_data(), np.uint8).reshape(OH, OW, 4).copy()
    return a          # cairo ARGB32 on little-endian = B, G, R, A (premultiplied)


# ---- the back wall: dark bricks, and a lit copy for when the fire is bright -------------------------------
def draw_wall():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, OW, OH); c = cairo.Context(s)
    c.set_source_rgb(0.035, 0.022, 0.016); c.paint()                       # mortar
    bw, bh = 74, 26
    for row in range(OH // bh + 2):
        y = row * bh
        for col in range(-1, OW // bw + 2):
            x = col * bw + (bw // 2 if row % 2 else 0)
            t = rng.uniform(0.7, 1.15)
            c.set_source_rgb(0.15 * t, 0.085 * t, 0.06 * t)
            c.rectangle(x + 2, y + 2, bw - 4, bh - 4); c.fill()
            # soot: darker towards the top and the middle, where the smoke goes
    g = cairo.LinearGradient(0, 0, 0, OH)
    g.add_color_stop_rgba(0, 0, 0, 0, 0.92); g.add_color_stop_rgba(0.55, 0, 0, 0, 0.5); g.add_color_stop_rgba(1, 0, 0, 0, 0.15)
    c.set_source(g); c.paint()
    return surface_to_bgra(s)[:, :, :3]


def light_map():
    """Warm light from the fire falling on the wall: strongest low in the middle."""
    yy, xx = np.mgrid[0:OH, 0:OW].astype(np.float32)
    d = np.sqrt(((xx - OW / 2) / 560) ** 2 + ((yy - OH * 0.85) / 470) ** 2)
    m = np.clip(1.1 - d, 0, 1) ** 2.2
    tint = np.array([0.35, 0.72, 1.0], np.float32)                        # B, G, R: warm orange
    return np.clip(m[..., None] * tint * 255, 0, 255).astype(np.uint8)


# ---- logs ---------------------------------------------------------------------------------------------------
def log_path(c, x0, y0, x1, y1, r):
    ang = math.atan2(y1 - y0, x1 - x0); length = math.hypot(x1 - x0, y1 - y0)
    c.save(); c.translate(x0, y0); c.rotate(ang)
    c.move_to(0, -r); c.line_to(length, -r * 0.92)
    c.curve_to(length + r * 0.5, -r * 0.92, length + r * 0.5, r * 0.92, length, r * 0.92)
    c.line_to(0, r); c.curve_to(-r * 0.5, r, -r * 0.5, -r, 0, -r); c.close_path()
    return ang, length


def draw_logs():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, OW, OH); c = cairo.Context(s)
    logs = [  # back-left, back-right (leaning in), front (lying across)
        (420, 714, 705, 560, 33), (880, 716, 565, 556, 35), (150, 694, 1130, 706, 46)]
    for (x0, y0, x1, y1, r) in logs:
        ang, length = log_path(c, x0, y0, x1, y1, r)
        g = cairo.LinearGradient(0, -r, 0, r)                               # lit from above by the fire
        g.add_color_stop_rgb(0, 0.55, 0.24, 0.07); g.add_color_stop_rgb(0.18, 0.24, 0.11, 0.05)
        g.add_color_stop_rgb(0.6, 0.07, 0.04, 0.025); g.add_color_stop_rgb(1, 0.02, 0.015, 0.01)
        c.set_source(g); c.fill_preserve()
        c.set_source_rgba(0, 0, 0, 0.45); c.set_line_width(1.5); c.stroke()
        c.set_line_width(1.6)                                               # bark grooves along the log
        for _ in range(int(length / 9)):
            yy = rng.uniform(-r * 0.8, r * 0.8); xs = rng.uniform(0, length); xe = xs + rng.uniform(25, 90)
            c.move_to(xs, yy); c.curve_to(xs + 20, yy + rng.uniform(-3, 3), xe - 20, yy + rng.uniform(-3, 3), min(xe, length), yy)
            c.set_source_rgba(0.01, 0.005, 0.0, rng.uniform(0.2, 0.5)); c.stroke()
        c.restore()
    # the front log's cut end, with rings, at its left end
    x0, y0, r = 150, 694, 46
    c.save(); c.translate(x0 - 2, y0); c.scale(0.42, 1)
    c.arc(0, 0, r, 0, 2 * math.pi); c.set_source_rgb(0.33, 0.21, 0.12); c.fill()
    for k in range(1, 6):
        c.arc(0, 0, r * k / 6, 0, 2 * math.pi); c.set_source_rgba(0.12, 0.07, 0.04, 0.7); c.set_line_width(2.5); c.stroke()
    c.restore()
    a = surface_to_bgra(s)
    return a[:, :, :3].copy(), a[:, :, 3].copy()


# ---- embers: two layers that flicker separately ---------------------------------------------------------------
def soft(a, k=1.6, sigma=6):
    small = cv2.resize(a, (OW // 4, OH // 4), interpolation=cv2.INTER_AREA)
    glow = cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma), (OW, OH))
    return cv2.addWeighted(cv2.GaussianBlur(a, (0, 0), 1.4), 0.8, glow, k, 0)


def draw_bed(seed):
    """The coal bed, drawn behind the logs: seen through the gaps."""
    r = random.Random(seed)
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, OW, OH); c = cairo.Context(s)
    c.set_source_rgb(0, 0, 0); c.paint()
    for _ in range(140):
        x = min(950, max(330, r.gauss(640, 150))); y = r.uniform(612, 700); rad = r.uniform(4, 12)
        hot = r.random() ** 2
        c.set_source_rgb(0.95, 0.18 + 0.4 * hot, 0.02 + 0.1 * hot)
        c.arc(x, y, rad, 0, 2 * math.pi); c.fill()
    return soft(surface_to_bgra(s)[:, :, :3], 1.4, 8)


def draw_cracks(seed):
    """Glowing cracks on the logs, drawn over them."""
    r = random.Random(seed)
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, OW, OH); c = cairo.Context(s)
    c.set_source_rgb(0, 0, 0); c.paint()
    for _ in range(45):
        x = r.uniform(260, 1060); y = r.uniform(686, 716)                   # along the front log's lower half
        c.move_to(x, y); c.line_to(x + r.uniform(-14, 14), y + r.uniform(3, 10))
        c.set_source_rgb(0.95, r.uniform(0.25, 0.5), 0.04); c.set_line_width(r.uniform(1.2, 2.6)); c.stroke()
    for _ in range(25):                                                     # and the leaning logs' undersides
        u = r.random(); side = r.random() < 0.5
        x, y = (360 + 340 * u, 716 - 124 * u) if side else (930 - 355 * u, 718 - 130 * u)
        c.move_to(x, y + 14); c.line_to(x + r.uniform(-10, 10), y + 22)
        c.set_source_rgb(0.95, r.uniform(0.25, 0.5), 0.04); c.set_line_width(r.uniform(1.2, 2.4)); c.stroke()
    return soft(surface_to_bgra(s)[:, :, :3], 0.9, 4)


def vignette():
    yy, xx = np.mgrid[0:OH, 0:OW].astype(np.float32)
    d = np.sqrt(((xx - OW / 2) / (OW * 0.62)) ** 2 + ((yy - OH * 0.55) / (OH * 0.7)) ** 2)
    v = np.clip(1.25 - 0.75 * d ** 1.8, 0.25, 1)
    return np.repeat((v * 255).astype(np.uint8)[..., None], 3, axis=2)


def fire_lut():
    stops = [(0, (0, 0, 0)), (30, (60, 6, 0)), (70, (150, 25, 2)), (110, (215, 70, 8)), (150, (245, 125, 20)),
             (190, (255, 180, 50)), (230, (255, 225, 120)), (255, (255, 245, 200))]
    lut = np.zeros((1, 256, 3), np.uint8)
    for i in range(256):
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= i <= b:
                t = (i - a) / (b - a)
                rgb = [ca[k] + (cb[k] - ca[k]) * t for k in range(3)]
                lut[0, i] = (rgb[2], rgb[1], rgb[0]); break
    return lut


class Sparks:
    def __init__(self):
        self.p = []; self.r = random.Random(3)

    def step(self, dt):
        r = self.r
        if r.random() < 0.5:                                                # about 15 a second
            self.p.append([r.gauss(640, 150), r.uniform(560, 640), r.uniform(-25, 25), -r.uniform(70, 210), 0.0, r.uniform(0.8, 2.4), r.random() * 6])
        for q in self.p:
            q[4] += dt; q[0] += (q[2] + 30 * math.sin(q[4] * 3 + q[6])) * dt; q[1] += q[3] * dt; q[3] *= 0.995
        self.p = [q for q in self.p if q[4] < q[5] and q[1] > -10]

    def draw(self, img):
        for x, y, _, _, age, life, _ in self.p:
            k = 1 - age / life
            col = (int(40 * k), int(150 * k + 40 * k * k), int(255 * min(1, k + 0.3)))
            cv2.circle(img, (int(x * 4), int(y * 4)), 4 + (4 if k > 0.7 else 0), col, -1, cv2.LINE_AA, 2)


def frames():
    heat = subprocess.run(['./fire', str(N), str(STEPS), str(COOL)], capture_output=True, check=True).stdout
    heat = np.frombuffer(heat, np.uint8).reshape(N, SH, SW)
    wall = draw_wall()
    lit = cv2.multiply(wall, light_map(), scale=3.2 / 255)
    dim = cv2.multiply(wall, np.full_like(wall, 255), scale=0.22 / 255)
    logs, alpha = draw_logs()
    inv = cv2.merge([255 - alpha] * 3)
    e1, e2, cracks = draw_bed(1), draw_bed(2), draw_cracks(3)
    vig = vignette(); lut = fire_lut(); sparks = Sparks()
    means = heat.reshape(N, -1).mean(1); means = means / means.mean()
    level = 1.0
    ph = [rng.random() * 6 for _ in range(6)]
    for i in range(N):
        t = i / FPS
        up = cv2.GaussianBlur(cv2.resize(heat[i], (OW, OH), interpolation=cv2.INTER_CUBIC), (0, 0), 1.6)
        col = cv2.LUT(cv2.merge([up, up, up]), lut)
        small = cv2.GaussianBlur(cv2.resize(col, (SW, SH), interpolation=cv2.INTER_AREA), (0, 0), 9)
        fire = cv2.addWeighted(col, 1.0, cv2.resize(small, (OW, OH)), 0.75, 0)
        level += (means[i] - level) * 0.25
        img = cv2.addWeighted(dim, 1.0, lit, float(np.clip(0.55 + 0.45 * level, 0.3, 1.1)), 0)
        img = cv2.add(img, fire)
        w1 = 0.55 + 0.2 * math.sin(t * 1.3 + ph[0]) + 0.1 * math.sin(t * 3.7 + ph[1])
        w2 = 0.55 + 0.2 * math.sin(t * 0.9 + ph[2]) + 0.1 * math.sin(t * 4.3 + ph[3])
        img = cv2.addWeighted(img, 1.0, e1, w1 * (0.8 + 0.2 * level), 0)       # the coal bed, behind the logs
        img = cv2.addWeighted(img, 1.0, e2, w2 * (0.8 + 0.2 * level), 0)
        img = cv2.add(cv2.multiply(img, inv, scale=1 / 255), logs)
        w3 = 0.6 + 0.25 * math.sin(t * 1.7 + ph[4]) + 0.15 * math.sin(t * 5.1 + ph[5])
        img = cv2.addWeighted(img, 1.0, cracks, w3, 0)
        sparks.step(1 / FPS); sparks.draw(img)
        yield cv2.multiply(img, vig, scale=1 / 255)


def main():
    if sys.argv[1] == 'stills':
        want = set(int(a) for a in sys.argv[2:])
        for i, f in enumerate(frames()):
            if i in want: cv2.imwrite('/tmp/fire_%03d.png' % i, f)
            if i >= max(want): break
        return
    out = sys.argv[2]
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '%dx%d' % (OW, OH),
                           '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-profile:v', 'high',
                           '-level', '4.0', '-pix_fmt', 'yuv420p', '-g', '60', '-movflags', '+faststart', '-an', out], stdin=subprocess.PIPE)
    head = []
    for i, f in enumerate(frames()):
        if i < F: head.append(f); continue                                  # kept to fade the end into
        if i < L: ff.stdin.write(f.tobytes()); continue
        j = i - L                                                           # the last second fades into frame F
        ff.stdin.write(cv2.addWeighted(f, 1 - j / F, head[j], j / F, 0).tobytes())
    ff.stdin.close(); ff.wait()
    cv2.imwrite(out.rsplit('.', 1)[0] + '.jpg', head[F - 1], [cv2.IMWRITE_JPEG_QUALITY, 82])


if __name__ == '__main__':
    main()
