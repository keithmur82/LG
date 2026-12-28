"""Turns the filmed clip into the Reading mode loop: holds the camera still, crops to the firebox, warms the
colour, fades the edges, and crossfades the end into the start so it loops without a jump.

    curl -O https://assets.mixkit.co/videos/2707/2707-2160.mp4
    python3 film.py 2707-2160.mp4 ../../media/fireplace.mp4      # also writes fireplace.jpg and fireplace-loop.mp4 beside it

fireplace-loop.mp4 is one pass, in pieces the TV app (1.5.2+) feeds to the player over and over so it never restarts.
fireplace.mp4 is the plain fallback, several passes long.

Footage: "A fireplace lit at Christmas time", Mixkit Stock Video Free License
https://mixkit.co/free-stock-video/a-fireplace-lit-at-christmas-time-2707/
Needs OpenCV and ffmpeg.
"""
import os, subprocess, sys
import numpy as np, cv2

OW, OH, FADE, REPEATS = 1920, 1080, 36, 5
X0, Y0, CW = 170, 486, 2670                   # the crop, in the last frame's 4K pixels (the camera's closest point)
CROP = np.float64([[OW / CW, 0, -X0 * OW / CW], [0, OW / CW, -Y0 * OW / CW], [0, 0, 1]])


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


def look():
    """Edge fade (multiplier per pixel) and a colour curve per channel (B, G, R): less pink, more amber."""
    y, x = np.mgrid[0:OH, 0:OW].astype(np.float32)
    d = np.sqrt(((x / OW - .5) / .62) ** 2 + ((y / OH - .52) / .66) ** 2)
    v = 1 - np.clip((d - .45) / .55, 0, 1) ** 1.6 * .93
    v = cv2.GaussianBlur(v, (0, 0), 20)[..., None]
    i = np.linspace(0, 1, 256)
    lut = np.stack([i ** 1.6 * .78, i ** 1.22 * .88, i ** 1.14 * .95], 1)
    return v, np.uint8(np.clip(lut * 255, 0, 255)).reshape(1, 256, 3)


def encode(loop, repeats, flags, out):
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '%dx%d' % (OW, OH),
        '-r', '24000/1001', '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '26', '-maxrate', '5M',
        '-bufsize', '10M', '-profile:v', 'high', '-level', '4.1', '-pix_fmt', 'yuv420p', '-g', '48', '-movflags', flags, out],
        stdin=subprocess.PIPE)
    for _ in range(repeats):
        for f in loop: enc.stdin.write(f.tobytes())
    enc.stdin.close()
    assert enc.wait() == 0


def main(src, out):
    cap, frames = cv2.VideoCapture(src), []
    while True:
        ok, f = cap.read()
        if not ok: break
        frames.append(f)
    path = camera_path(frames)
    v, lut = look()
    done = []
    for f, H in zip(frames, path):
        f = cv2.warpPerspective(f, CROP @ H, (OW, OH), flags=cv2.INTER_AREA if CW > OW * 2 else cv2.INTER_LINEAR)
        done.append(np.uint8(cv2.LUT(f, lut) * v))
    n = len(done) - FADE
    loop = []
    for i in range(n):
        if i < FADE:                          # the clip's last frames give way to its first ones
            a = (i + 1) / (FADE + 1); a = a * a * (3 - 2 * a)
            loop.append(cv2.addWeighted(done[i], a, done[n + i], 1 - a, 0))
        else:
            loop.append(done[i])
    encode(loop, REPEATS, '+faststart', out)  # a longer file, so the TV's player restarts it less often
    encode(loop, 1, '+frag_keyframe+empty_moov+default_base_moof+negative_cts_offsets', os.path.splitext(out)[0] + '-loop.mp4')
    cv2.imwrite(os.path.splitext(out)[0] + '.jpg', loop[len(loop) // 2], [cv2.IMWRITE_JPEG_QUALITY, 82])
    print('%d frames a loop, %.1f s, %.1f MB' % (n, n * REPEATS * 1.001 / 24, os.path.getsize(out) / 1e6))


if __name__ == '__main__':
    main(*sys.argv[1:3])
