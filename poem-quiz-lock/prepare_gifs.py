#!/usr/bin/env python3
"""Convert and optimize drag-and-dropped quiz GIFs so they animate in the browser.

This is a build-time tool, NOT part of the app (the app itself stays pure
stdlib). It requires Pillow on the machine you run it on:

    pip install pillow
    python3 prepare_gifs.py

Workflow:
1. Drag your GIFs (e.g. downloaded from Tenor) into gifs/correct/ or
   gifs/incorrect/ — the folder configured as quiz.gifs_folder in config.json.
2. Run this script. It scans both folders and:
   - converts .webp/.png/.jpg images to .gif (Tenor sometimes serves webp),
   - shrinks oversized GIFs to quiz.gif_max_size pixels,
   - samples GIFs with too many frames down to quiz.gif_max_frames,
   - keeps the animation: all frames are preserved (sampled if needed) and
     the result loops forever.
3. Copy the folder to the Pi (or run the script directly on the Pi if you
   installed Pillow there). The app picks up new GIFs without a restart.

Existing .gif files are normalized in place; other formats get a new .gif
next to the original (the original is kept, the app only serves .gif).
"""

import json
import math
import os

from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

QUIZ = CONFIG.get("quiz", {})
GIFS_FOLDER = QUIZ.get("gifs_folder", "gifs")
MAX_SIZE = int(QUIZ.get("gif_max_size", 128))
MAX_FRAMES = int(QUIZ.get("gif_max_frames", 24))
FRAME_MS = int(QUIZ.get("gif_frame_ms", 100))


def load_frames(path):
    """Return (frames, durations) for any Pillow-readable image."""
    im = Image.open(path)
    frames = []
    durations = []
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        frames.append(im.convert("RGBA"))
        durations.append(im.info.get("duration") or FRAME_MS)
    return frames, durations


def normalize(frames, durations):
    """Sample frames and resize so the GIF is small enough to play smoothly."""
    if len(frames) > MAX_FRAMES:
        step = math.ceil(len(frames) / MAX_FRAMES)
        frames = frames[::step]
        durations = durations[::step]
    resized = []
    for frame in frames:
        if max(frame.size) > MAX_SIZE:
            scale = MAX_SIZE / max(frame.size)
            frame = frame.resize(
                (max(1, round(frame.width * scale)), max(1, round(frame.height * scale))),
                Image.LANCZOS,
            )
        resized.append(frame)
    return resized, durations


def save_gif(frames, durations, out_path):
    tmp = out_path + ".tmp"
    try:
        frames[0].save(
            tmp,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            disposal=2,
        )
        os.replace(tmp, out_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def process_folder(kind):
    folder = os.path.join(BASE_DIR, GIFS_FOLDER, kind)
    if not os.path.isdir(folder):
        print("Skipping missing folder: %s" % folder)
        return
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext == ".gif":
            out_path = path
        elif ext in (".webp", ".png", ".jpg", ".jpeg"):
            out_path = os.path.splitext(path)[0] + ".gif"
        else:
            continue
        try:
            if ext == ".gif":
                im = Image.open(path)
                if (max(im.size) <= MAX_SIZE
                        and getattr(im, "n_frames", 1) <= MAX_FRAMES):
                    print("%s: %s kept as-is (already within limits)" % (kind, name))
                    continue
            frames, durations = load_frames(path)
            frames, durations = normalize(frames, durations)
            save_gif(frames, durations, out_path)
            print("%s: %s -> %s (%d frames, %dx%d)"
                  % (kind, name, os.path.basename(out_path), len(frames),
                     frames[0].width, frames[0].height))
        except Exception as exc:
            print("%s: FAILED %s: %s" % (kind, name, exc))


def main():
    print("Scanning %s/ (max %dpx, max %d frames, %d ms/frame)"
          % (GIFS_FOLDER, MAX_SIZE, MAX_FRAMES, FRAME_MS))
    for kind in ("correct", "incorrect"):
        process_folder(kind)


if __name__ == "__main__":
    main()
