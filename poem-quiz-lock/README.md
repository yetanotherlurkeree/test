# Poem, Quiz & Lock Key

A tiny gift-game web app for **Raspberry Pi 1 Model B** (and any other Pi).
Pure Python 3 standard library — **no dependencies to install**, roughly 20 MB RAM.

## How it works

1. **Poem** (`/poem`) — shows a poem and reveals the *poem key number* at the end.
2. **Quiz** (`/quiz`) — multiple-choice and open questions loaded from `questions.csv`.
   Finishing the quiz reveals the *quiz key number*.
3. **Lock key** (`/lock`) — enter both numbers to unlock and show the **gift card**.

Players open the app in any browser on the same network: `http://<pi-address>:8080`

## Files

| File | Purpose |
|------|---------|
| `app.py` | The whole application (single file, stdlib only) |
| `config.json` | Port, the two key numbers, and the gift card text/code |
| `poem.txt` | The poem text (plain text, shown as-is) |
| `questions.csv` | Quiz questions, see format below |
| `poem-quiz-lock.service` | Example systemd unit for autostart at boot |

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

## Install on the Pi

1. Use **Raspberry Pi OS Lite** (no desktop needed). Python 3 is included.
2. Copy this folder to the Pi, e.g. `/home/pi/poem-quiz-lock`:
   ```bash
   scp -r poem-quiz-lock pi@<pi-address>:/home/pi/
   ```
3. Edit `config.json`: set your own key numbers and gift card message/code.
   Edit `poem.txt` and `questions.csv` to personalize the game.
4. Start it:
   ```bash
   cd /home/pi/poem-quiz-lock
   python3 app.py
   ```
5. On a phone or laptop on the same Wi-Fi, open `http://<pi-address>:8080`.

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
