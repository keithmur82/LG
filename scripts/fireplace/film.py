"""Turns the filmed clip into the Reading mode loop: holds the camera still at its widest view, keeps the whole
fireplace (firebox, stone sides, tiled mantel, hearth) in a dark room, warms the colour, and crossfades the end into
the start so it loops without a jump.

The camera moves in during the clip, so later frames miss the outer edges. Only the firebox comes from every frame;
the surround is a still of the same clip's first frames, and it brightens and dims with the fire.

    curl -O https://assets.mixkit.co/videos/2707/2707-2160.mp4
    python3 film.py 2707-2160.mp4 ../../media/fireplace.mp4      # also writes fireplace.jpg beside it

Footage: "A fireplace lit at Christmas time", Mixkit Stock Video Free License
https://mixkit.co/free-stock-video/a-fireplace-lit-at-christmas-time-2707/
Needs OpenCV and ffmpeg.
"""
import os, subprocess, sys
import numpy as np, cv2

OW, OH, FADE, REPEATS = 1920, 1080, 30, 5
COOLING = np.float32([3.4, 2.1, 1.1])           # a flame fades out through orange (B, G, R), not through grey
X0, Y0, CW = -161, -20, 1316                   # the crop, in the first frame's pixels at 1280 wide
K = OW / CW
CROP = np.float64([[K, 0, -X0 * K], [0, K, -Y0 * K], [0, 0, 1]]) @ np.diag([1 / 3, 1 / 3, 1.])     # from 4K pixels
FIREBOX = [(154, 273), (822, 268), (829, 606), (776, 640), (776, 688), (172, 688)]
FIREPLACE = [(63, 166), (918, 159), (921, 268), (930, 330), (933, 600), (906, 640), (906, 722), (20, 722), (26, 706),
             (82, 700), (82, 600), (66, 560), (66, 280)]
WALLS = [[(154, 273), (362, 273), (385, 440), (305, 625), (172, 688)],
         [(748, 268), (822, 268), (829, 606), (776, 640), (748, 575)]]
CANDLES = [[(82, 598), (137, 598), (137, 708), (82, 708)], [(868, 604), (922, 604), (922, 712), (868, 712)]]


def camera_path(frames):
    """Homography from each frame to the last one, from the bricks and tiles (not the flames), smoothed over time."""
    small = [cv2.cvtColor(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for f in frames]
    h, w = small[0].shape
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2)
    mask = np.zeros((h, w), np.uint8)
    mask[:, int(w * .06):int(w * .72)] = 255
    mask[int(h * .2):int(h * .72), int(w * .28):int(w * .58)] = 0      # flames
    step = [np.eye(3)]                                                  # frame i -> frame i-1
    for a, b in zip(small, small[1:]):
        p = cv2.goodFeaturesToTrack(b, 900, .004, 9, mask=mask)
        q, ok, _ = cv2.calcOpticalFlowPyrLK(b, a, p, None, winSize=(25, 25))
        H, _ = cv2.findHomography(p[ok == 1], q[ok == 1], cv2.RANSAC, .6)
        step.append(H)
    to_first = [np.eye(3)]
    for H in step[1:]:
        to_first.append(to_first[-1] @ H)
    last = np.linalg.inv(to_first[-1])
    pts = np.array([cv2.perspectiveTransform(corners, last @ H).reshape(-1) for H in to_first])
    t = np.linspace(-1, 1, len(frames))
    smooth = np.stack([np.polyval(np.polyfit(t, pts[:, k], 9), t) for k in range(8)], 1)
    print('camera moved up to %.0f px, smoothing changed it by at most %.2f px' % (abs(pts - pts[-1]).max(), abs(pts - smooth).max()))
    S = np.diag([2., 2., 1.])
    return [S @ cv2.getPerspectiveTransform(corners.reshape(4, 2), np.float32(p).reshape(4, 2)) @ np.linalg.inv(S) for p in smooth]


def shape(points, blur):
    m = np.zeros((OH, OW), np.float32)
    cv2.fillPoly(m, [np.int32([((x - X0) * K, (y - Y0) * K) for x, y in points])], 1.)
    return cv2.GaussianBlur(m, (0, 0), blur)[..., None]


def look():
    """How bright each pixel is (the room round the fireplace stays dark), and a warmer curve per channel (B, G, R)."""
    y = np.mgrid[0:OH, 0:OW][0].astype(np.float32)[..., None] / K + Y0
    room = shape(FIREPLACE, 4) * (1 - np.clip((y - 690) / 32, 0, 1) * .75)
    i = np.linspace(0, 1, 256)
    lut = np.stack([i ** 1.6 * .78, i ** 1.22 * .88, i ** 1.14 * .95], 1)
    return room, np.uint8(np.clip(lut * 255, 0, 255)).reshape(1, 256, 3)


def main(src, out):
    cap, frames = cv2.VideoCapture(src), []
    while True:
        ok, f = cap.read()
        if not ok: break
        frames.append(f)
    path = camera_path(frames)
    first = np.linalg.inv(path[0])
    warped = [cv2.warpPerspective(f, CROP @ first @ H, (OW, OH), flags=cv2.INTER_AREA) for f, H in zip(frames, path)]
    still = np.mean([w.astype(np.float32) for w in warped[:10]], 0)
    # the sides and mantel are dim in the clip: lift them, but not the red candles
    surround = 255 * (still / 255) ** .74 * 1.35 * (1 - .5 * sum(shape(c, 3) for c in CANDLES))
    fire, walls, (room, lut) = shape(FIREBOX, 5), sum(shape(w, 14) for w in WALLS), look()
    soft = lambda f: cv2.resize(cv2.GaussianBlur(cv2.resize(f, (OW // 8, OH // 8), interpolation=cv2.INTER_AREA), (0, 0), 5), (OW, OH)) + 4
    still_light = soft(still)
    glow = np.array([w[::8, ::8].astype(np.float32)[fire[::8, ::8, 0] > .9].mean() for w in warped])
    glow = np.convolve(np.pad(glow / glow.mean(), 2, 'edge'), np.ones(5) / 5, 'valid')

    def compose(k):
        w = warped[k].astype(np.float32)
        lit = still * (soft(w) / still_light)            # brick walls: one still, lit by this frame's fire
        w += (lit - w) * walls
        return w * fire + surround * (1 - fire) * (1 + (glow[k] - 1) * 1.2)

    n = len(warped) - FADE
    base = np.percentile(np.stack([compose(k) for k in range(0, len(warped), 24)]).astype(np.float32), 15, axis=0).astype(np.float32)
    loop = []
    for i in range(n):
        f = compose(i)
        if i < FADE:                          # the clip's last frames give way to its first ones
            a = (i + 1) / (FADE + 1); a = a * a * (3 - 2 * a)
            f = base + (f - base) * a ** COOLING + (compose(n + i) - base) * (1 - a) ** COOLING
        loop.append(np.uint8(cv2.LUT(np.uint8(np.clip(f, 0, 255)), lut) * room))
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '%dx%d' % (OW, OH),
        '-r', '24000/1001', '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '26', '-maxrate', '5M',
        '-bufsize', '10M', '-profile:v', 'high', '-level', '4.1', '-pix_fmt', 'yuv420p', '-g', '48', '-movflags', '+faststart', out],
        stdin=subprocess.PIPE)
    for _ in range(REPEATS):                  # a longer file, so the TV's player restarts it less often
        for f in loop: enc.stdin.write(f.tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    cv2.imwrite(os.path.splitext(out)[0] + '.jpg', loop[len(loop) // 2], [cv2.IMWRITE_JPEG_QUALITY, 82])
    print('%d frames a loop, %.1f s, %.1f MB' % (n, n * REPEATS * 1.001 / 24, os.path.getsize(out) / 1e6))


if __name__ == '__main__':
    main(*sys.argv[1:3])
