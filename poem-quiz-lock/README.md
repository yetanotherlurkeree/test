# Poem & Quiz Gift Game — Match Minds

A tiny gift-game web app for **Raspberry Pi 1 Model B** (and any other Pi).
Pure Python 3 standard library — **no dependencies to install**, roughly 20 MB RAM.

## Design

Pages use a colorful, older **Apple/Aqua-inspired theme**: a glossy blue
header, red/yellow/green window dots, colorful buttons, pastel answer rows,
and a blue gift card with a gold accent. Solid background colors, centered
block layout, simple links, and GET forms keep every page usable in Dillo.
Gradients, rounded corners, and shadows are optional enhancements that
lightweight browsers can ignore — no JavaScript or external assets are used.

## How it works

The app runs fully **standalone on the Pi** — no network or internet needed.
Start it and open `http://localhost:8080/poem-quiz-lock/` directly, or
`http://localhost/poem-quiz-lock/` through lighttpd, in a browser on the Pi
itself (e.g. Dillo). Route examples below omit the configured prefix.
The app guides the player through a fixed flow:

1. **Welcome page** (`/`) — shows a configurable name, a picture, and an intro
   text explaining the game. A *Start* button advances to the poem.
2. **Poem** (`/poem`, step 1) — shows the poem from `poem.md` (markdown
   formatting is kept).
3. **Quiz** (`/quiz`, step 2) — **one question at a time**, loaded from
   `questions_dani.csv` (multiple-choice and open). After **every** answer a
   feedback **GIF** shows whether it was correct or not (picked at random from
   `gifs/correct/` or `gifs/incorrect/`). There is **no score**: you must
   answer each question **correctly** to advance — a wrong answer shows a
   *Try again* link back to the same question (the expected answer stays hidden). Multiple-choice answers are
   **plain links** and open answers use a **GET form** (no POST forms, no
   redirects), so the quiz works in lightweight browsers like Dillo.
   After the quiz you **choose**: play the extra 2-player game, or go straight to the result (gift card). At the end you can play the game again, go to the result, play the quiz again, or go back to start. The choice and end-page buttons are stacked vertically.
4. **Collab game: Match Minds** (`/collab`, step 3) — a turn-based game for
   **2 players on this one screen**:
   - Play **3 rounds** (configurable via `collab.rounds`).
   - Player 1 **secretly picks a color**, then passes the screen.
   - Player 2 tries to pick the **same** color — Player 1's choice is never shown.
   - Choices are big **colored, numbered buttons** (1 · Red, 2 · Blue, …) —
     click one to pick it.
   - Win by matching in at least **2 of 3 rounds** (`collab.needed`).
   - The collaboration is in the talking *between* rounds: build a shared
     language so you can predict each other.
   - Every game step uses its **own path** (`/collab/round/1/p1`,
     `/collab/round/1/p2`, …). Round transitions are validated, so stale or
     repeated links cannot skip rounds, repeat rounds, or erase a pick.
   - Too few matches shows an **animated disappointment GIF**
     (`disappointment.gif`) with a *Play the game again* button.
   - Win and the **gift card** appears.

## Files

| File | Purpose |
|------|---------|
| `app.py` | The whole application (single file, stdlib only) |
| `config.json` | Port, base path, welcome page, quiz settings, collab game, gift card |
| `poem.md` | The poem in markdown; formatting (line breaks, `*italic*`, `**bold**`, `# heading`) is preserved |
| `welcome.jpg` | Local welcome picture in a fixed 240×180 (4:3) frame; not included in git |
| `disappointment.gif` | Animated GIF shown after too few Match Minds matches (replace with your own) |
| `gifs/correct/`, `gifs/incorrect/` | Drop folder for quiz feedback GIFs; one random GIF per answer, scanned live (no restart needed) |
| `prepare_gifs.py` | Optional converter (needs Pillow): turns dragged-and-dropped files into optimized animated GIFs |
| `questions.csv` | Example questions; copy or rename it to `questions_dani.csv` |
| `gift_code.txt` | The gift card code — **not committed to git** (see below) |
| `gift_code.txt.example` | Template for `gift_code.txt`; copy it and fill in your real code |
| `poem-quiz-lock.service` | Example systemd unit for autostart at boot |
| `poem-quiz-lock-lighttpd.conf` | Lighttpd reverse-proxy rule for `/poem-quiz-lock/` |

## Configuration (`config.json`)

```json
{
  "host": "127.0.0.1",
  "port": 8080,
  "base_path": "/poem-quiz-lock",
  "welcome": {
    "name": "Daniel",
    "picture": "welcome.jpg",
    "intro": "Santa and Sinterklaas welcome Daniel! Press Start to continue."
  },
  "quiz": {
    "questions_file": "questions_dani.csv",
    "gifs_folder": "gifs",
    "gif_max_size": 128,
    "gif_max_frames": 24,
    "gif_frame_ms": 100
  },
  "collab": {
    "intro": "Match Minds: pick the same color...",
    "rounds": 3,
    "needed": 2,
    "choices": [
      { "name": "Red", "color": "#e74c3c" },
      { "name": "Blue", "color": "#3498db" },
      { "name": "Green", "color": "#27ae60" },
      { "name": "Yellow", "color": "#f1c40f" }
    ]
  },
  "gift_card": { "title": "PlayStation Gift Card", "message": "..." }
}
```

- `host` — `"127.0.0.1"` (default) serves only the Pi itself. Keep this
  loopback setting when using lighttpd; use `"0.0.0.0"` only for intentional
  direct network access without a reverse proxy.
- `base_path` — URL prefix used in links and accepted by the router. The
  current value is `/poem-quiz-lock` for lighttpd. Set it to `""` to generate
  unprefixed URLs for a dedicated root deployment.
- `welcome.name` — shown in the welcome title ("Welcome, Daniel!").
- `welcome.picture` — file name of the picture shown in a fixed 240×180 (4:3)
  frame on the welcome page. Put the file next to `app.py`; PNG, JPG, GIF, SVG
  and WebP are supported. Modern browsers keep the whole image visible with
  `object-fit: contain`; Dillo uses the fixed HTML width and height.
- `welcome.intro` — intro text. `\n` makes a line break; `**bold**` and
  `*italic*` work here too.
- `quiz.questions_file` — CSV file with the quiz questions, configured as
  `questions_dani.csv`. It must exist next to `app.py` before the app starts.
- `quiz.gifs_folder` — folder containing the `correct/` and `incorrect/`
  subfolders with quiz feedback GIFs (default `gifs`).
- `quiz.gif_max_size` / `quiz.gif_max_frames` / `quiz.gif_frame_ms` — limits
  used by `prepare_gifs.py` when converting dragged-and-dropped GIFs.
- `collab.choices` — the colored, numbered choices (name + color) players pick.
- `collab.rounds` / `collab.needed` — number of rounds and matches needed to win.
- `collab.intro` — explanation shown on the collab game lobby page.

Game state (round, picks, matches) lives in memory: restarting the app resets
the collab game. One game is played at a time.

## Gift card code (kept out of git)

The gift card is a **PlayStation gift card**; its title and message are in
`config.json` under `gift_card`. The **code itself is read from
`gift_code.txt`**, a file that is **excluded from git** via `.gitignore`, so
the real code never gets committed or pushed.

```bash
cd poem-quiz-lock
cp gift_code.txt.example gift_code.txt   # then edit in your real code
```

The file is read every time the gift card is shown, so updating the code
needs no restart. `gift_code.txt.example` (a dummy code) is the only version
tracked in git.

## Where do the questions go?

Put your questions CSV at **`poem-quiz-lock/questions_dani.csv`**, in the same
folder as `app.py`. The current configuration uses this filename, and the app
will not start if the file is missing.

The repository includes **`questions.csv` only as a starter example**. Copy or
rename it to `questions_dani.csv`, or provide your own file. Your local
`questions_dani.csv` is not committed unless you explicitly add it to git.

Questions are read at app startup and every time a quiz round is restarted.
After changing the CSV, click **Restart quiz** or restart the app to load it.

## Quiz CSV format

```
type,question,optionA,optionB,optionC,optionD,answer
mc,What is the capital of France?,Paris,London,Berlin,Madrid,A
mc,Which planet is known as the Red Planet?,Venus,Mars,Jupiter,Saturn,B
open,In your own words: what is the most important invention of the 20th century and why?,,,,,the internet
```

- `mc`: multiple choice. `answer` is the letter of the correct option (`A`–`D`).
- `open`: free-text answer. Options are left empty. The answer is marked correct
  when the player's text contains the key words of the expected answer
  (case-insensitive, so "The Internet!" matches "the internet").

## Add your own quiz GIFs (drag & drop)

1. Drag GIFs (e.g. downloaded from Tenor) into `gifs/correct/` or
   `gifs/incorrect/` — or into any folder set as `quiz.gifs_folder`.
   The app scans these folders on **every answer**, so new GIFs are used
   immediately, no restart needed. One random GIF is shown per answer.
2. If a download is too large, has too many frames, or is not actually a GIF
   (Tenor sometimes serves `.webp` instead), run the converter where the
   files are:
   ```bash
   pip install pillow
   python3 prepare_gifs.py
   ```
   It converts `.webp`/`.png`/`.jpg` to `.gif`, shrinks oversized GIFs to
   `quiz.gif_max_size` pixels, samples long animations down to
   `quiz.gif_max_frames` frames, and keeps everything looping so the
   animation plays. GIFs already within the limits are left untouched.
   The app itself stays pure stdlib — Pillow is only needed for this
   optional conversion step.

## Install on the Pi

1. Use **Raspberry Pi OS Lite** (no desktop needed). Python 3 is included.
2. Copy this folder to the Pi, e.g. `/home/pi/poem-quiz-lock`:
   ```bash
   scp -r poem-quiz-lock pi@<pi-address>:/home/pi/
   ```
3. Edit `config.json`: set your own name, picture, intro text, collab puzzle
   and gift card message. Put the gift code in `gift_code.txt` (see below).
   Edit `poem.md` and `questions_dani.csv`
   to personalize the game.
4. Start it:
   ```bash
   cd /home/pi/poem-quiz-lock
   python3 app.py
   ```
5. Open `http://localhost:8080/poem-quiz-lock/` in a browser on the Pi (e.g.
   Dillo) — this works fully offline, no network needed. To use an existing
   lighttpd server instead, follow the reverse-proxy steps below and keep
   `"host": "127.0.0.1"`.

## Autostart at boot (optional)

```bash
sudo cp poem-quiz-lock.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now poem-quiz-lock
```

Edit the unit first if your folder or user differs from `/home/pi/poem-quiz-lock`.

## Use with lighttpd

Keep the Python app running through its systemd service on `127.0.0.1:8080`.
Lighttpd forwards only `/poem-quiz-lock` and its subpaths, so other lighttpd
content remains untouched. No URL-rewrite module is needed.

On DietPi/Debian, run these commands from the project folder:

```bash
sudo lighttpd-enable-mod proxy
sudo cp poem-quiz-lock-lighttpd.conf /etc/lighttpd/conf-available/
sudo ln -sf ../conf-available/poem-quiz-lock-lighttpd.conf /etc/lighttpd/conf-enabled/poem-quiz-lock-lighttpd.conf
sudo lighttpd -tt -f /etc/lighttpd/lighttpd.conf
sudo systemctl restart lighttpd
```

Then open `http://localhost/poem-quiz-lock/` on the Pi. If lighttpd is
intentionally accessible from other devices, use
`http://<pi-address>/poem-quiz-lock/` instead. If you change `base_path`,
update the matching prefix in `poem-quiz-lock-lighttpd.conf` as well.

## Notes for the Pi 1 Model B

- No framework, no database, no JavaScript libraries: the server is one Python
  process serving small HTML pages. It runs comfortably on 512 MB RAM.
- The Python backend listens on port `8080` (no root needed). Lighttpd can
  listen on port `80` and forward `/poem-quiz-lock/` to this backend. Only
  change the backend port when not using the provided lighttpd configuration.
- To stop: `Ctrl+C`, or `sudo systemctl stop poem-quiz-lock` when running as a service.
