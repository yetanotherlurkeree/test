#!/usr/bin/env python3
"""Generate a static, no-JavaScript quiz (Dillo-compatible) from a CSV file.

Usage:
    python3 generate_dillo.py <quiz.csv> <output-dir>

CSV format (header required):
    type,question,optionA,optionB,optionC,optionD,answer
    type "mc"   = multiple choice, answer is the letter A-D
    type "open" = open question, answer is free text (self-graded)

Output: <output-dir>/index.html plus one page per quiz state
(q<question>_<score>_<last-correct>.html), animated feedback GIFs in
<output-dir>/img/correct/ and <output-dir>/img/incorrect/, and a
README.txt. Open index.html in Dillo or any browser.
Only the Python 3 standard library is required.
"""

import csv
import math
import os
import struct
import sys

W = H = 64  # GIF canvas size

# ---------------------------------------------------------------- GIF writer

class BitWriter:
    def __init__(self):
        self.buf = bytearray()
        self.cur = 0
        self.n = 0

    def write(self, code, size):
        self.cur |= code << self.n
        self.n += size
        while self.n >= 8:
            self.buf.append(self.cur & 0xFF)
            self.cur >>= 8
            self.n -= 8

    def flush(self):
        if self.n:
            self.buf.append(self.cur & 0xFF)
            self.cur = 0
            self.n = 0


def lzw(pixels, mcs=2):
    """GIF LZW with a clear code before every pixel, so the code width
    never grows and no dictionary tracking is needed.
    NOTE: with mcs=2 the clear/eoi codes are 4 and 5, so pixel values
    must stay below 4 (4-color palettes only)."""
    assert all(0 <= p < (1 << mcs) for p in pixels), 'pixel value collides with clear/eoi'
    clear = 1 << mcs
    eoi = clear + 1
    bw = BitWriter()
    bw.write(clear, mcs + 1)
    for p in pixels:
        bw.write(clear, mcs + 1)
        bw.write(p, mcs + 1)
    bw.write(eoi, mcs + 1)
    bw.flush()
    data = bytes(bw.buf)
    out = bytes([mcs])
    for i in range(0, len(data), 255):
        chunk = data[i:i + 255]
        out += bytes([len(chunk)]) + chunk
    return out + b"\x00"


def write_gif(path, frames, palette, delay=12):
    n = len(palette)
    exp = max(1, (n - 1).bit_length())      # smallest e with 2^e >= n colors
    entries = 1 << exp
    packed = 0x80 | 0x70 | (exp - 1)         # GCT present, 8-bit color res, size
    out = bytearray(b"GIF89a")
    out += struct.pack("<HH", W, H) + bytes([packed, 0, 0])
    for c in palette:
        out += bytes(c)
    out += bytes(3 * (entries - n))        # pad GCT to the declared size
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + struct.pack("<H", 0) + b"\x00"
    for px in frames:
        out += b"\x21\xf9\x04\x00" + struct.pack("<H", delay) + b"\x00\x00"
        out += b"\x2c" + struct.pack("<HHHH", 0, 0, W, H) + b"\x00"
        out += lzw(px)
    out += b"\x3b"
    with open(path, "wb") as f:
        f.write(bytes(out))


# ------------------------------------------------------------- drawing

def grid():
    return [[0] * W for _ in range(H)]


def fc(g, cx, cy, r, c):
    for y in range(H):
        for x in range(W):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                g[y][x] = c


def line(g, x0, y0, x1, y1, wdt, c):
    steps = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
    for i in range(steps):
        t = i / (steps - 1)
        fc(g, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, wdt / 2, c)


def arc(g, cx, cy, r, a0, a1, wdt, c):
    steps = int(abs(a1 - a0) * 2) + 1
    for i in range(steps):
        a = math.radians(a0 + (a1 - a0) * i / (steps - 1))
        fc(g, cx + r * math.cos(a), cy + r * math.sin(a), wdt / 2, c)


def fill_poly(g, pts, c):
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            for x in range(int(xs[i]), int(xs[i + 1]) + 1):
                if 0 <= x < W and 0 <= y < H:
                    g[y][x] = c


def flat(g):
    return [p for row in g for p in row]


BG = (0x2A, 0x52, 0x98)
GREEN = (0x22, 0xC5, 0x5E)
DGREEN = (0x15, 0x80, 0x3D)
RED = (0xEF, 0x44, 0x44)
DRED = (0xB9, 0x1C, 0x1C)
WHITE = (255, 255, 255)
YELLOW = (0xFA, 0xCC, 0x15)
DARK = (0x1E, 0x3C, 0x72)


def disc(g, cx, cy, r, main, edge):
    fc(g, cx, cy, r, edge)
    fc(g, cx, cy, r - 3, main)


def sc(x, y, s):
    return (32 + (x - 32) * s, 32 + (y - 32) * s)


def star_pts(s):
    pts = []
    for i in range(10):
        r = 24 if i % 2 == 0 else 10
        a = math.radians(-90 + i * 36)
        pts.append(sc(32 + r * math.cos(a), 32 + r * math.sin(a), s))
    return pts


PULSE = [1.0, 1.12, 1.0, 1.12, 1.0, 1.0]
SHAKE = [0, 3, -3, 2, -2, 0]


def correct_frames(variant):
    frames = []
    for s in PULSE:
        g = grid()
        if variant == 1:      # pulsing green disc + white check
            disc(g, 32, 32, 26 * s, 1, 2)
            a = sc(20, 34, s)
            b = sc(28, 42, s)
            c = sc(46, 22, s)
            line(g, a[0], a[1], b[0], b[1], 6, 3)
            line(g, b[0], b[1], c[0], c[1], 6, 3)
        elif variant == 2:    # pulsing white star
            fill_poly(g, star_pts(s), 3)
        else:                 # pulsing green smiley
            disc(g, 32, 32, 26 * s, 1, 2)
            fc(g, *sc(24, 26, s), 3 * s, 2)
            fc(g, *sc(40, 26, s), 3 * s, 2)
            arc(g, 32, 32, 13 * s, 25, 155, 3, 2)
        frames.append(flat(g))
    palette = [BG, GREEN, DGREEN, WHITE]
    return frames, palette


def incorrect_frames(variant):
    frames = []
    for dx in SHAKE:
        g = grid()
        if variant == 1:      # shaking red disc + white X
            disc(g, 32 + dx, 32, 26, 1, 2)
            line(g, 22 + dx, 22, 42 + dx, 42, 6, 3)
            line(g, 42 + dx, 22, 22 + dx, 42, 6, 3)
        elif variant == 2:    # shaking red sad face
            disc(g, 32 + dx, 32, 26, 1, 2)
            fc(g, 24 + dx, 26, 3, 3)
            fc(g, 40 + dx, 26, 3, 3)
            arc(g, 32 + dx, 34, 13, 200, 340, 3, 3)
        else:                 # shaking red disc + white exclamation
            disc(g, 32 + dx, 32, 26, 1, 2)
            line(g, 32 + dx, 16, 32 + dx, 38, 6, 3)
            fc(g, 32 + dx, 47, 4, 3)
        frames.append(flat(g))
    palette = [BG, RED, DRED, WHITE]
    return frames, palette


# ------------------------------------------------------------- HTML pages

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def page(title, body):
    return ('<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN">'
            '<html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
            "<title>" + esc(title) + "</title></head>"
            '<body bgcolor="#1e3c72" text="#ffffff" link="#facc15" vlink="#facc15">'
            '<center><table width="600" cellpadding="20" cellspacing="0" border="0" '
            'bgcolor="#2a5298"><tr><td align="center">' + body +
            "</td></tr></table></center></body></html>")


def feedback(c, v):
    if c == "1":
        return ('<p><img src="img/correct/%d.gif" width="64" height="64" alt="Correct"></p>'
                '<p><font color="#4ade80" size="5"><b>Correct! Well done!</b></font></p>') % v
    if c == "0":
        return ('<p><img src="img/incorrect/%d.gif" width="64" height="64" alt="Incorrect"></p>'
                '<p><font color="#f87171" size="5"><b>Incorrect!</b></font></p>') % v
    return ""


def fname(i, s, c):
    return "q%d_%d_%s.html" % (i, s, c)


def question_page(questions, i, s, c):
    q = questions[i - 1]
    n = len(questions)
    v = (i + s) % 3 + 1  # pick one of the 3 GIF variants
    body = "<h1>Quiz Time!</h1>" + feedback(c, v)
    body += "<p>Question %d of %d &mdash; Score so far: %d</p><hr>" % (i, n, s)
    body += "<h2>" + esc(q["question"]) + "</h2>"
    if q["type"] == "open":
        body += "<p>Write your answer down, then choose:</p>"
        body += ('<p><a href="%s"><b>I answered correctly</b></a> &nbsp; '
                 '<a href="%s"><b>I answered incorrectly</b></a></p>') % (
                     fname(i + 1, s + 1, "1"), fname(i + 1, s, "0"))
        body += "<p>(A good answer: " + esc(q["answer"]) + ")</p>"
    else:
        body += "<p>"
        for L in ["A", "B", "C", "D"]:
            opt = q.get(("option" + L).lower(), "")
            if not opt:
                continue
            ok = q["answer"].upper() == L
            body += ('<a href="%s">%s. %s</a><br>') % (
                fname(i + 1, s + (1 if ok else 0), "1" if ok else "0"), L, esc(opt))
        body += "</p>"
    return page("Question %d" % i, body)


def result_page(n, s, c):
    pct = s / n
    v = (s + 1) % 3 + 1
    emoji = "&#127942;" if pct == 1 else ("&#128516;" if pct >= 0.5 else "&#128170;")
    msg = ("Perfect score! You are a quiz champion!" if pct == 1
           else "Good job! You passed the quiz." if pct >= 0.5
           else "Keep practicing — try again!")
    body = ("<h1>Finished!</h1>" + feedback(c, v)
            + "<h2>Your score: %d / %d</h2>" % (s, n)
            + '<p style="font-size:48px">' + emoji + "</p><p>" + msg + "</p>"
            + '<p><a href="index.html"><b>Play again</b></a></p>')
    return page("Result", body)


# ------------------------------------------------------------------- main

N_VARIANTS = 3


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    csv_path, out_dir = sys.argv[1], sys.argv[2]
    with open(csv_path, newline="", encoding="utf-8") as f:
        questions = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                     for row in csv.DictReader(f)]
    n = len(questions)
    if n == 0:
        sys.exit("No questions found in %s" % csv_path)

    img_dir = os.path.join(out_dir, "img")
    os.makedirs(os.path.join(img_dir, "correct"), exist_ok=True)
    os.makedirs(os.path.join(img_dir, "incorrect"), exist_ok=True)
    for v in range(1, N_VARIANTS + 1):
        frames, palette = correct_frames(v)
        write_gif(os.path.join(img_dir, "correct", "%d.gif" % v), frames, palette)
        frames, palette = incorrect_frames(v)
        write_gif(os.path.join(img_dir, "incorrect", "%d.gif" % v), frames, palette)

    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page("Quiz Time!",
                     "<h1>&#127881; Quiz Time!</h1><p>%d questions. Good luck!</p>"
                     '<p><a href="%s"><b>Start the quiz</b></a></p>'
                     % (n, fname(1, 0, "s"))))

    count = 1
    for i in range(1, n + 1):
        for s in range(i):
            for c in (["s"] if i == 1 else ["0", "1"]):
                with open(os.path.join(out_dir, fname(i, s, c)), "w", encoding="utf-8") as f:
                    f.write(question_page(questions, i, s, c))
                count += 1
    for s in range(n + 1):
        for c in ["0", "1"]:
            with open(os.path.join(out_dir, fname(n + 1, s, c)), "w", encoding="utf-8") as f:
                f.write(result_page(n, s, c))
            count += 1

    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write("Static quiz generated by generate_dillo.py from %s.\n"
                "Open index.html in Dillo or any browser: dillo index.html\n"
                "Feedback GIFs live in img/correct/ and img/incorrect/.\n"
                % os.path.basename(csv_path))
    print("Generated %d HTML pages + %d GIFs in %s"
          % (count, 2 * N_VARIANTS, out_dir))


if __name__ == "__main__":
    main()
