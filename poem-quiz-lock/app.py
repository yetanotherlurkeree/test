#!/usr/bin/env python3
"""Poem, quiz, lock-key and collab-game web app for Raspberry Pi 1 Model B.

Pure Python 3 standard library: nothing to install, low memory footprint.
Run:  python3 app.py
Open: http://<pi-address>:8080

Flow: welcome page -> poem -> quiz -> collab game -> gift card.
The quiz asks one question at a time, shows a feedback GIF after every
answer (gifs/correct/ or gifs/incorrect/) and always displays the score.
"""

import csv
import html
import json
import os
import random
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

APP_VERSION = "2026-12-18.18-turns"

STOPWORDS = {"the", "a", "an", "of", "in", "is", "it", "to", "and", "or", "by", "on", "for", "with"}

CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}


def load_config():
    with open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def load_poem():
    with open(os.path.join(BASE_DIR, "poem.md"), encoding="utf-8") as f:
        return f.read().strip()


def questions_file():
    """CSV with the quiz questions, in the project folder (configurable)."""
    return CONFIG.get("quiz", {}).get("questions_file", "questions.csv")


def load_questions():
    questions = []
    with open(os.path.join(BASE_DIR, questions_file()), newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            qtype = (row.get("type") or "").strip().lower()
            if qtype not in ("mc", "open"):
                continue
            questions.append({
                "type": qtype,
                "question": (row.get("question") or "").strip(),
                "options": {
                    "A": (row.get("optionA") or "").strip(),
                    "B": (row.get("optionB") or "").strip(),
                    "C": (row.get("optionC") or "").strip(),
                    "D": (row.get("optionD") or "").strip(),
                },
                "answer": (row.get("answer") or "").strip(),
            })
    return questions


def quiz_gifs_folder():
    """Configurable drop folder for quiz feedback GIFs (default: gifs/)."""
    return CONFIG.get("quiz", {}).get("gifs_folder", "gifs")


def feedback_gifs(kind):
    """GIFs in <gifs_folder>/<kind>/. Scanned live so drag-and-drop works
    without restarting the app. Run prepare_gifs.py to convert/optimize
    GIFs that are too large or not real GIFs (e.g. Tenor downloads)."""
    folder = os.path.join(BASE_DIR, quiz_gifs_folder(), kind)
    try:
        return sorted(f for f in os.listdir(folder) if f.lower().endswith(".gif"))
    except OSError:
        return []


CONFIG = load_config()
POEM = load_poem()
QUESTIONS = load_questions()
COLLAB = CONFIG.get("collab", {})

GAME_LOCK = threading.Lock()
GAME = {"turn": 1, "attempts_left": 3, "solved": False}

QUIZ_LOCK = threading.Lock()
QUIZ = {"index": 0, "answers": {}}  # index -> (correct, expected)


def collab_expected_code():
    mapping = COLLAB.get("symbols", {})
    return "".join(str(mapping.get(s, "?")) for s in COLLAB.get("code", []))


def collab_attempts_left():
    with GAME_LOCK:
        return GAME["attempts_left"]


def quiz_reset():
    global QUESTIONS
    with QUIZ_LOCK:
        QUESTIONS = load_questions()  # pick up CSV changes (e.g. after git pull)
        QUIZ["index"] = 0
        QUIZ["answers"] = {}


def quiz_state():
    with QUIZ_LOCK:
        index = QUIZ["index"]
        answers = dict(QUIZ["answers"])
    correct, expected = answers.get(index, (None, ""))
    return {
        "index": index,
        "answered": index in answers,
        "last_correct": correct,
        "last_expected": expected,
    }


def normalize(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return " ".join(text.split())


def open_answer_correct(expected, given):
    """An open answer is correct when it contains the key words of the expected answer."""
    key_words = [w for w in normalize(expected).split() if w not in STOPWORDS]
    given_norm = normalize(given)
    if not given_norm:
        return False
    if not key_words:
        return True
    return all(w in given_norm for w in key_words)


def grade_question(q, given):
    """Return (correct, expected_answer_text) for one question."""
    if q["type"] == "mc":
        correct = given.upper() == q["answer"].upper()
        expected = "%s. %s" % (q["answer"].upper(), q["options"].get(q["answer"].upper(), ""))
    else:
        correct = open_answer_correct(q["answer"], given)
        expected = q["answer"]
    return correct, expected


def render_markdown(text):
    """Small markdown subset: # headings, **bold**, *italic*.

    Line breaks are preserved by the CSS `white-space: pre-line` of the
    containers that use this, so poems keep their exact formatting.
    """
    text = html.escape(text)
    text = re.sub(r"^# (.+)$", r"<h2>\1</h2>", text, flags=re.M)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*\n]+)\*", r"<em>\1</em>", text)
    return text


STYLE = """
* { box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Helvetica Neue', Helvetica, Arial, 'Liberation Sans', 'DejaVu Sans', sans-serif;
       font-size: 17px; background: #f5f5f7; color: #1d1d1f; margin: 0; padding: 24px 16px;
       line-height: 1.47; -webkit-font-smoothing: antialiased; }
main { max-width: 640px; margin: 24px auto; background: #ffffff; border-radius: 18px; text-align: center;
       padding: 40px 36px; box-shadow: 0 4px 24px rgba(0,0,0,0.06); }
h1 { font-size: 32px; line-height: 1.1; font-weight: 700; letter-spacing: -0.02em;
     margin: 0 0 20px; color: #1d1d1f; }
h2 { font-size: 21px; font-weight: 600; letter-spacing: -0.01em; color: #1d1d1f; margin: 28px 0 12px; }
p { margin: 0 0 16px; }
a { color: #0071e3; text-decoration: none; }
a:hover { text-decoration: underline; }
nav { margin: 20px 0 8px; text-align: center; }
nav a { display: inline-block; margin: 6px 8px 6px 0; padding: 12px 24px;
        background: #0071e3; color: #ffffff; border-radius: 980px;
        font-size: 17px; font-weight: 500; text-decoration: none; }
nav a:hover { background: #0077ed; text-decoration: none; }
nav a.btn-game { background: #0071e3; }
nav a.btn-game:hover { background: #0077ed; }
nav a.btn-result { background: #248a3d; }
nav a.btn-result:hover { background: #1f7a33; }
.welcome-pic { text-align: center; margin: 8px 0 24px; }
.welcome-pic img { max-width: 240px; width: 60%; height: auto; border-radius: 16px; }
.intro { white-space: pre-line; }
.poem { white-space: pre-line; font-family: 'New York', Georgia, 'Times New Roman', serif;
        font-size: 19px; font-style: italic; line-height: 1.6; padding: 8px 0 20px; }
.poem h2 { font-style: normal; }
.progress { text-align: center; font-weight: 600; font-size: 15px; color: #6e6e73;
            background: #f5f5f7; border-radius: 980px; padding: 8px 16px; margin: 0 0 24px; }
.question { border-top: 1px solid #d2d2d7; padding: 20px 0 8px; }
.question p { margin: 0 0 16px; font-weight: 600; font-size: 19px; }
.option-link { display: block; background: #f5f5f7; border-radius: 12px; padding: 14px 18px;
               margin: 10px 0; text-decoration: none; color: #1d1d1f; font-size: 17px;
               text-align: center; }
.option-link:hover { background: #e8e8ed; text-decoration: none; }
input[type=text], input[type=number] { width: 100%; padding: 12px 14px; font-size: 17px;
        font-family: inherit; border: 1px solid #d2d2d7; border-radius: 12px; margin: 8px 0 16px;
        text-align: center;
        background: #ffffff; color: #1d1d1f; }
input[type=text]:focus, input[type=number]:focus { outline: none; border-color: #0071e3;
        box-shadow: 0 0 0 3px rgba(0,113,227,0.25); }
button, input[type=submit] { background: #0071e3; color: #ffffff; border: none; border-radius: 980px;
        padding: 12px 26px; font-size: 17px; font-weight: 500; font-family: inherit;
        cursor: pointer; margin-top: 8px; }
button:hover, input[type=submit]:hover { background: #0077ed; }
label { font-weight: 500; }
.correct { color: #248a3d; }
.wrong { color: #d70015; }
.feedback { text-align: center; }
.feedback img { width: 96px; height: 96px; border-radius: 16px; }
.feedback p { font-size: 19px; }
.gift-card { background: #1d1d1f; color: #f5f5f7; border-radius: 20px; padding: 32px 28px;
             text-align: center; margin: 24px 0; box-shadow: 0 8px 28px rgba(0,0,0,0.18); }
.gift-card h2 { color: #ffffff; margin-top: 0; }
.gift-card p { color: #d2d2d7; }
.gift-code { font-family: 'SF Mono', Menlo, Consolas, monospace; font-size: 24px;
             letter-spacing: 0.08em; background: #ffffff; color: #1d1d1f;
             border-radius: 12px; padding: 14px; margin: 20px 0 12px; }
.gift-card .small { color: #86868b; }
.symbols { font-size: 40px; letter-spacing: 0.2em; text-align: center; padding: 16px 0; }
.mapping { font-size: 21px; text-align: center; list-style: none; padding: 0; }
.mapping li { padding: 8px 0; }
.attempts { text-align: center; font-weight: 600; color: #6e6e73; }
.disappointed { text-align: center; }
.disappointed img { width: 200px; max-width: 80%; border-radius: 16px; }
.small { font-size: 13px; color: #6e6e73; }
@media (max-width: 640px) {
  body { padding: 0; }
  main { margin: 0; max-width: none; border-radius: 0; box-shadow: none; padding: 28px 20px; }
}
@media (prefers-color-scheme: dark) {
  body { background: #000000; color: #f5f5f7; }
  main { background: #1c1c1e; box-shadow: none; }
  h1, h2, .question p, .intro, .poem, .option-link { color: #f5f5f7; }
  .progress, .option-link { background: #2c2c2e; }
  .option-link:hover { background: #3a3a3c; }
  .question { border-top-color: #38383a; }
  input[type=text], input[type=number] { background: #1c1c1e; color: #f5f5f7; border-color: #38383a; }
  .small, .progress, .attempts { color: #86868b; }
  a { color: #2997ff; }
  nav a { background: #0a84ff; color: #ffffff; }
  .gift-card { border: 1px solid #38383a; }
}
"""


def page(title, body):
    footer = "<p class='small' style='text-align:center'>&mdash; poem-quiz-lock v%s &mdash;</p>" % APP_VERSION
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>%s</title><style>%s</style></head><body><center><main align='center'>"
            "<h1>%s</h1>%s%s</main></center></body></html>") % (
        html.escape(title), STYLE, html.escape(title), body, footer)


def progress_line(text):
    return "<p class='progress'>%s</p>" % text


def welcome_page():
    welcome = CONFIG.get("welcome", {})
    name = welcome.get("name", "")
    title = "Welcome%s!" % (", " + name if name else "")
    body = ("<div class='welcome-pic'><img src='/picture' alt='Welcome picture'></div>"
            "<p class='intro'>%s</p>"
            "<nav><a href='/poem'>Start &rarr;</a></nav>"
            % render_markdown(welcome.get("intro", "")))
    return page(title, body)


def poem_page():
    body = ("<div class='poem'>%s</div>"
            "<nav><a href='/quiz/restart'>Continue to the quiz &rarr;</a></nav>"
            % render_markdown(POEM))
    return page("Step 1: The Poem", body)


def quiz_question_page(state):
    index = state["index"]
    q = QUESTIONS[index]
    parts = [progress_line("Question %d of %d" % (index + 1, len(QUESTIONS)))]
    parts.append("<div class='question'><p>%s</p>" % html.escape(q["question"]))
    if q["type"] == "mc":
        # Plain links instead of radio buttons: works in any browser,
        # including lightweight ones like Dillo with limited form support.
        for letter in ("A", "B", "C", "D"):
            text = q["options"].get(letter)
            if not text:
                continue
            parts.append("<a class='option-link' href='/quiz/answer?q=%d&a=%s'>%s. %s</a>"
                         % (index + 1, letter, letter, html.escape(text)))
    else:
        # GET form: the answer travels in the query string, no POST needed.
        parts.append("<form method='get' action='/quiz/answer'>")
        parts.append("<input type='hidden' name='q' value='%d'>" % (index + 1))
        parts.append("<input type='text' name='a' placeholder='Your answer...'>")
        parts.append("<input type='submit' value='Answer'>")
        parts.append("</form>")
    parts.append("</div>")
    parts.append("<p class='small'><a href='/quiz/restart'>Restart quiz</a></p>")
    return page("Step 2: The Quiz", "".join(parts))


def quiz_feedback_page(state):
    correct = state["last_correct"]
    kind = "correct" if correct else "incorrect"
    gifs = feedback_gifs(kind)
    parts = [progress_line("Question %d of %d" % (state["index"] + 1, len(QUESTIONS)))]
    parts.append("<div class='feedback'>")
    if gifs:
        gif = random.choice(gifs)
        parts.append("<img src='/quiz-gif/%s/%s' alt='%s'>"
                     % (kind, html.escape(gif), "Correct" if correct else "Incorrect"))
    if correct:
        parts.append("<p class='correct'><strong>Correct! Well done!</strong></p>")
    else:
        parts.append("<p class='wrong'><strong>Incorrect! Try again.</strong></p>")
    parts.append("</div>")
    if correct:
        last = state["index"] == len(QUESTIONS) - 1
        next_q = state["index"] + 2
        label = "See result" if last else "Next question"
        parts.append("<nav><a href='/quiz?q=%d'>%s &rarr;</a></nav>" % (next_q, label))
    else:
        # Mastery quiz: no advancing until the correct answer is given.
        parts.append("<nav><a href='/quiz?q=%d'>Try again &rarr;</a></nav>"
                     % (state["index"] + 1))
    return page("Step 2: The Quiz", "".join(parts))


def quiz_final_page(state):
    body = ("<p>Quiz finished &mdash; well done!</p>"
            "<h2>Choose your next step</h2>"
            "<nav><a class='btn-game' href='/collab'>Play the extra 2-player game &rarr;</a>"
            "<a class='btn-result' href='/collab/result'>Go to result &rarr;</a></nav>"
            "<p class='small'><a href='/quiz/restart'>Play the quiz again</a></p>")
    return page("Quiz finished", body)


def quiz_answer(q_text, given):
    """Grade one answer. q_text is the 1-based question number taken from the
    link/form itself, so feedback always matches the question answered."""
    given = given.strip()
    try:
        q = int(q_text)
    except ValueError:
        q = 0
    with QUIZ_LOCK:
        if q >= 1:
            QUIZ["index"] = min(max(q - 1, 0), len(QUESTIONS))
        index = QUIZ["index"]
        if index < len(QUESTIONS):
            # Always grade the latest answer: the score is derived from one
            # stored result per question, so re-grading cannot double-count.
            # Re-submitting the same answer is idempotent; a different answer
            # correctly updates the result and the score.
            QUIZ["answers"][index] = grade_question(QUESTIONS[index], given)
    print("quiz answer: q=%d index=%d given=%r" % (q, index, given), flush=True)
    return quiz_feedback_page(quiz_state())


def quiz_all_correct():
    with QUIZ_LOCK:
        return (len(QUIZ["answers"]) == len(QUESTIONS)
                and all(correct for correct, _ in QUIZ["answers"].values()))


def quiz_first_open_index():
    with QUIZ_LOCK:
        for i in range(len(QUESTIONS)):
            if i not in QUIZ["answers"] or not QUIZ["answers"][i][0]:
                return i
    return len(QUESTIONS)


def quiz_current_page(query=None):
    if query and "q" in query:
        try:
            n = int(query["q"][0])
        except (ValueError, IndexError):
            n = 1
        with QUIZ_LOCK:
            QUIZ["index"] = min(max(n - 1, 0), len(QUESTIONS))
    state = quiz_state()
    if state["index"] >= len(QUESTIONS):
        if quiz_all_correct():
            return quiz_final_page(state)
        # Not every question answered correctly yet: back to the first open one.
        index = quiz_first_open_index()
        with QUIZ_LOCK:
            QUIZ["index"] = index
        return quiz_question_page(quiz_state())
    if state["answered"] and state["last_correct"]:
        return quiz_feedback_page(state)
    return quiz_question_page(state)


def collab_lobby_body(note=""):
    body = ""
    if note:
        body += "<p class='correct'>%s</p>" % html.escape(note)
    body += ("<p>%s</p>"
             "<p><strong>Pass &amp; Solve</strong> &mdash; play on this one screen. "
             "Player 1 and Player 2 take turns looking; the other looks away. "
             "Nobody sees the whole answer, so you must talk to each other!</p>"
             "<nav><a href='/collab/turn'>Start game &rarr;</a></nav>"
             "<p class='small'>Attempts left: %d</p>"
             % (html.escape(COLLAB.get("intro", "")), collab_attempts_left()))
    return body


def collab_lobby_page(note=""):
    return page("Step 3: The Collab Game", collab_lobby_body(note))


def collab_guess_form():
    return ("<form method='get' action='/collab/guess'>"
            "<label>The 4-digit code<br>"
            "<input type='text' name='code' inputmode='numeric' pattern='[0-9]*'></label>"
            "<input type='submit' value='Try code'>"
            "</form>")


def collab_turn_page():
    with GAME_LOCK:
        solved = GAME["solved"]
        turn = GAME["turn"]
    if solved:
        return gift_card_page()
    parts = ["<p class='attempts'>Attempts left: %d</p>" % collab_attempts_left()]
    if turn == 1:
        parts.append("<h2>Player 1 &mdash; Player 2, look away!</h2>"
                     "<p>You know what the symbols <strong>mean</strong>. Memorize them, "
                     "then pass the screen.</p>")
        mapping = COLLAB.get("symbols", {})
        items = "".join("<li>%s = <strong>%s</strong></li>"
                        % (html.escape(sym), html.escape(str(d)))
                        for sym, d in mapping.items())
        parts.append("<ul class='mapping'>%s</ul>" % items)
        parts.append("<nav><a href='/collab/pass?p=2'>Done &mdash; pass to Player 2 &rarr;</a></nav>")
    else:
        parts.append("<h2>Player 2 &mdash; Player 1, look away!</h2>"
                     "<p>You know the <strong>order</strong> of the symbols. Memorize it, "
                     "then pass the screen.</p>")
        seq = "".join(html.escape(sym) for sym in COLLAB.get("code", []))
        parts.append("<div class='symbols'>%s</div>" % seq)
        parts.append("<nav><a href='/collab/pass?p=1'>Done &mdash; pass to Player 1 &rarr;</a></nav>")
    parts.append("<p>Think you know the code? Either player can enter it:</p>")
    parts.append(collab_guess_form())
    parts.append("<nav><a href='/collab'>Back to game info</a></nav>")
    return page("Pass & Solve — Player %d" % turn, "".join(parts))


def collab_pass_page(player):
    with GAME_LOCK:
        GAME["turn"] = player
    body = ("<h2>Pass the screen to Player %d</h2>"
            "<p>Player %d: tap below when you are ready. The other player, look away!</p>"
            "<nav><a href='/collab/turn'>Show Player %d's info &rarr;</a></nav>"
            % (player, player, player))
    return page("Pass & Solve", body)


def collab_retry_page(left):
    body = ("<p class='wrong'>Wrong code! <strong>%d</strong> attempt%s left.</p>"
            % (left, "" if left == 1 else "s"))
    body += collab_guess_form()
    body += "<nav><a href='/collab/turn'>Back to the game &rarr;</a></nav>"
    return page("Pass & Solve", body)


def disappointment_page():
    body = ("<div class='disappointed'>"
            "<img src='/disappointment.gif' alt='A sad face shedding a tear'>"
            "</div>"
            "<p>Three wrong codes&hellip; the gift stays locked. Or does it?</p>"
            "<form method='get' action='/collab/reset'>"
            "<input type='submit' value='Try again (3 new attempts)'>"
            "</form>"
            "<nav><a class='btn-result' href='/collab/result'>Go to result &rarr;</a>"
            "<a href='/quiz/restart'>Play the quiz again &rarr;</a>"
            "<a href='/'>Back to start &rarr;</a></nav>")
    return page("Oh no...", body)


def gift_code():
    """The gift code is read from gift_code.txt, which is NOT committed to git.
    Read on every render so updating the file needs no restart."""
    try:
        with open(os.path.join(BASE_DIR, "gift_code.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "(create gift_code.txt with your code)"


def gift_card_page():
    card = CONFIG["gift_card"]
    body = ("<p>You solved it together. Congratulations!</p>"
            "<div class='gift-card'>"
            "<h2>%s</h2>"
            "<p>%s</p>"
            "<div class='gift-code'>%s</div>"
            "<p class='small'>Show this code to claim your gift.</p>"
            "</div>"
            "<nav><a class='btn-result' href='/collab/result'>Go to result &rarr;</a>"
            "<a href='/quiz/restart'>Play the quiz again &rarr;</a>"
            "<a href='/'>Back to start &rarr;</a></nav>"
            % (html.escape(card["title"]), html.escape(card["message"]), html.escape(gift_code())))
    return page("Your gift!", body)


def collab_guess(code):
    code = code.strip()
    with GAME_LOCK:
        if GAME["solved"] or code == collab_expected_code():
            GAME["solved"] = True
            solved = True
            left = GAME["attempts_left"]
        else:
            GAME["attempts_left"] -= 1
            solved = False
            left = GAME["attempts_left"]
    if solved:
        return gift_card_page()
    if left > 0:
        return collab_retry_page(left)
    return disappointment_page()


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_asset(self, filename, content_type):
        full = os.path.normpath(os.path.join(BASE_DIR, filename))
        if not full.startswith(BASE_DIR + os.sep) or not os.path.isfile(full):
            self.send_error(404, "File not found")
            return
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_picture(self):
        name = os.path.basename(CONFIG.get("welcome", {}).get("picture", ""))
        ext = os.path.splitext(name)[1].lower()
        if not name or ext not in CONTENT_TYPES:
            self.send_error(404, "Picture not found")
            return
        self._send_asset(name, CONTENT_TYPES[ext])

    def _read_form(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8")
        return parse_qs(raw)

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/quiz"):
            print("GET %s" % self.path, flush=True)
        if path == "/":
            self._send(welcome_page())
        elif path == "/picture":
            self._send_picture()
        elif path == "/poem":
            self._send(poem_page())
        elif path == "/quiz":
            query = parse_qs(urlparse(self.path).query)
            self._send(quiz_current_page(query))
        elif path == "/quiz/answer":
            query = parse_qs(urlparse(self.path).query)
            self._send(quiz_answer((query.get("q") or [""])[0],
                                   (query.get("a") or [""])[0]))
        elif path == "/quiz/restart":
            quiz_reset()
            self._send(quiz_current_page())
        elif path.startswith("/quiz-gif/"):
            parts = path[len("/quiz-gif/"):].split("/")
            if (len(parts) == 2 and parts[0] in ("correct", "incorrect")
                    and parts[1].lower().endswith(".gif")):
                self._send_asset(os.path.join(quiz_gifs_folder(), parts[0], parts[1]), "image/gif")
            else:
                self.send_error(404, "GIF not found")
        elif path == "/collab":
            self._send(collab_lobby_page())
        elif path == "/collab/turn":
            self._send(collab_turn_page())
        elif path == "/collab/pass":
            query = parse_qs(urlparse(self.path).query)
            try:
                player = int((query.get("p") or [""])[0])
            except ValueError:
                player = 1
            if player not in (1, 2):
                player = 1
            self._send(collab_pass_page(player))
        elif path == "/collab/guess":
            query = parse_qs(urlparse(self.path).query)
            self._send(collab_guess((query.get("code") or [""])[0]))
        elif path == "/collab/reset":
            with GAME_LOCK:
                GAME["attempts_left"] = 3
                GAME["turn"] = 1
                GAME["solved"] = False
            self._send(collab_lobby_page("New round — you have 3 attempts again."))
        elif path == "/collab/result":
            if quiz_all_correct():
                self._send(gift_card_page())
            else:
                self._send(quiz_current_page())
        elif path == "/collab/gift":
            with GAME_LOCK:
                solved = GAME["solved"]
            self._send(gift_card_page() if solved else collab_lobby_page())
        elif path == "/disappointment.gif":
            self._send_asset("disappointment.gif", "image/gif")
        else:
            self._send(page("Not found", "<p>Page not found.</p><nav><a href='/'>Home</a></nav>"), 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/quiz"):
            print("POST %s" % self.path, flush=True)
        form = self._read_form()
        if path == "/quiz/answer":
            self._send(quiz_answer((form.get("q") or [""])[0],
                                   (form.get("answer") or [""])[0]))
        elif path == "/collab/guess":
            self._send(collab_guess((form.get("code") or [""])[0]))
        elif path == "/collab/reset":
            with GAME_LOCK:
                GAME["attempts_left"] = 3
                GAME["turn"] = 1
                GAME["solved"] = False
            self._send(collab_lobby_page("New round — you have 3 attempts again."))
        else:
            self._send(page("Not found", "<p>Page not found.</p>"), 404)

    def log_message(self, fmt, *args):
        pass  # keep the Pi's log quiet and save CPU


def main():
    host = CONFIG.get("host", "127.0.0.1")
    port = int(CONFIG.get("port", 8080))
    server = ThreadingHTTPServer((host, port), Handler)
    print("poem-quiz-lock version %s" % APP_VERSION)
    print("Listening on %s:%d" % (host, port))
    print("Standalone: open http://localhost:%d in a browser on the Pi (e.g. Dillo)." % port)
    print("Questions loaded: %d" % len(QUESTIONS))
    print("Feedback GIFs in %s/: correct=%d incorrect=%d"
          % (quiz_gifs_folder(), len(feedback_gifs("correct")), len(feedback_gifs("incorrect"))))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
