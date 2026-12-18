# Poem & Quiz Gift Game — with Collab Game

A tiny gift-game web app for **Raspberry Pi 1 Model B** (and any other Pi).
Pure Python 3 standard library — **no dependencies to install**, roughly 20 MB RAM.

## Design

Pages follow **Apple design principles**: system font stack, generous
whitespace, white rounded cards with subtle shadows on an Apple-gray
background, pill-shaped blue buttons, large tappable answer rows, a sleek
dark gift card, and automatic dark mode. Fancy CSS (rounded corners,
shadows, dark mode) is simply ignored by lightweight browsers like Dillo,
which still get a clean, readable page — no JavaScript anywhere.

## How it works

The app runs fully **standalone on the Pi** — no network or internet needed.
Start it and open `http://localhost:8080` in a browser on the Pi itself
(e.g. Dillo). The app guides the player through a fixed flow:

1. **Welcome page** (`/`) — shows a configurable name, a picture, and an intro
   text explaining the game. A *Start* button advances to the poem.
2. **Poem** (`/poem`, step 1) — shows the poem from `poem.md` (markdown
   formatting is kept).
3. **Quiz** (`/quiz`, step 2) — **one question at a time**, loaded from
   `questions.csv` (multiple-choice and open). After **every** answer a
   feedback **GIF** shows whether it was correct or not (picked at random from
   `gifs/correct/` or `gifs/incorrect/`). There is **no score**: you must
   answer each question **correctly** to advance — a wrong answer shows a
   *Try again* link back to the same question (the expected answer stays hidden). Multiple-choice answers are
   **plain links** and open answers use a **GET form** (no POST forms, no
   redirects), so the quiz works in lightweight browsers like Dillo.
   After the quiz you **choose**: play the extra 2-player game, or go straight to the result (gift card). At the end you can go to the result, play the quiz again, or go back to start.
4. **Collab game** (`/collab`, step 3) — the final challenge for **2 players**:
   - Player 1 opens `/collab/p1` and sees only what the symbols **mean**.
   - Player 2 opens `/collab/p2` and sees only the **order** of the symbols.
   - Neither page shows the whole answer, so they **must talk to each other**
     to work out the 4-digit code. Either player can enter guesses.
   - You get **3 attempts** (shared). Three wrong codes show an **animated
     disappointment GIF** (`disappointment.gif`) with a *Try again* button
     that starts a new round with 3 fresh attempts.
   - Solve the code together and the **gift card** appears.
   The collab game form uses GET as well.
   Standalone, both players share the Pi screen: open `/collab/p1` and
   `/collab/p2` in two browser windows. With `host` set to `"0.0.0.0"`,
   each player can instead use their own device on the network.

## Files

| File | Purpose |
|------|---------|
| `app.py` | The whole application (single file, stdlib only) |
| `config.json` | Port, welcome page, quiz settings, collab game, gift card |
| `poem.md` | The poem in markdown; formatting (line breaks, `*italic*`, `**bold**`, `# heading`) is preserved |
| `welcome.svg` | Default welcome picture (replace with your own PNG/JPG/GIF/SVG/WebP) |
| `disappointment.gif` | Animated GIF shown after 3 wrong collab-game codes (replace with your own) |
| `gifs/correct/`, `gifs/incorrect/` | Drop folder for quiz feedback GIFs; one random GIF per answer, scanned live (no restart needed) |
| `prepare_gifs.py` | Optional converter (needs Pillow): turns dragged-and-dropped files into optimized animated GIFs |
| `questions.csv` | Quiz questions, see format below |
| `gift_code.txt` | The gift card code — **not committed to git** (see below) |
| `gift_code.txt.example` | Template for `gift_code.txt`; copy it and fill in your real code |
| `poem-quiz-lock.service` | Example systemd unit for autostart at boot |

## Configuration (`config.json`)

```json
{
  "host": "127.0.0.1",
  "port": 8080,
  "welcome": {
    "name": "Daniel",
    "picture": "welcome.svg",
    "intro": "Welcome to this little game!\n\n... **Good luck!** ..."
  },
  "quiz": {
    "questions_file": "questions.csv",
    "gifs_folder": "gifs",
    "gif_max_size": 128,
    "gif_max_frames": 24,
    "gif_frame_ms": 100
  },
  "collab": {
    "intro": "One of you sees what the symbols mean...",
    "symbols": { "★": 3, "🔑": 7, "🎁": 1, "🎂": 8 },
    "code": ["🎂", "★", "🔑", "★"]
  },
  "gift_card": { "title": "PlayStation Gift Card", "message": "..." }
}
```

- `host` — `"127.0.0.1"` (default) serves only the Pi itself (standalone);
  set `"0.0.0.0"` to also serve other devices on the network.
- `welcome.name` — shown in the welcome title ("Welcome, Daniel!").
- `welcome.picture` — file name of the picture shown on the welcome page.
  Put the file next to `app.py`; PNG, JPG, GIF, SVG and WebP are supported.
- `welcome.intro` — intro text. `\n` makes a line break; `**bold**` and
  `*italic*` work here too.
- `quiz.questions_file` — CSV file with the quiz questions, in the project
  folder (default `questions.csv`).
- `quiz.gifs_folder` — folder containing the `correct/` and `incorrect/`
  subfolders with quiz feedback GIFs (default `gifs`).
- `quiz.gif_max_size` / `quiz.gif_max_frames` / `quiz.gif_frame_ms` — limits
  used by `prepare_gifs.py` when converting dragged-and-dropped GIFs.
- `collab.symbols` — what each symbol means (player 1's secret).
- `collab.code` — the symbol order (player 2's secret). The 4-digit answer is
  derived by replacing each symbol with its digit; with the example above the
  code is `8373`. Change symbols/code to make a new puzzle.
- `collab.intro` — explanation shown on the collab game lobby page.

Game state (attempts, solved) lives in memory: restarting the app resets the
collab game. One game is played at a time.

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

Put your questions CSV at **`poem-quiz-lock/questions.csv`** in the git repo —
the same folder as `app.py`. On the Pi this is
`/home/pi/poem-quiz-lock/questions.csv` (or wherever you copied the folder).
The file name is configurable via `quiz.questions_file` in `config.json`.

The file is tracked in git like any other file: edit it, commit, push, and
`git pull` on the Pi. Questions are read at app startup and every time a quiz
round is restarted, so after pulling, click **Restart quiz** (or restart the
app) to load the new questions.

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
   Edit `poem.md` and `questions.csv`
   to personalize the game.
4. Start it:
   ```bash
   cd /home/pi/poem-quiz-lock
   python3 app.py
   ```
5. Open `http://localhost:8080` in a browser on the Pi (e.g. Dillo) — this
   works fully offline, no network needed. To play from other devices instead,
   set `"host": "0.0.0.0"` in `config.json` and open `http://<pi-address>:8080`
   on the same network.

## Autostart at boot (optional)

```bash
sudo cp poem-quiz-lock.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now poem-quiz-lock
```

Edit the unit first if your folder or user differs from `/home/pi/poem-quiz-lock`.

## Notes for the Pi 1 Model B

- No framework, no database, no JavaScript libraries: the server is one Python
  process serving small HTML pages. It runs comfortably on 512 MB RAM.
- The server listens on port `8080` (no root needed). To use port 80, set
  `"port": 80` in `config.json` and run via the systemd unit (or with `sudo`).
- To stop: `Ctrl+C`, or `sudo systemctl stop poem-quiz-lock` when running as a service.
