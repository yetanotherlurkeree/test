#!/usr/bin/env python3
"""Poem, quiz and Match Minds web app for Raspberry Pi 1 Model B.

Pure Python 3 standard library: nothing to install, low memory footprint.
Run:  python3 app.py
Open: http://<pi-address>:8080/poem-quiz-lock/

Flow: welcome page -> poem -> quiz -> choice of collab game or gift card.
The quiz asks one question at a time and shows a feedback GIF after every
answer (gifs/correct/ or gifs/incorrect/).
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

APP_VERSION = "2026-12-23.1"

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
BASE_PATH = CONFIG.get("base_path", "").strip()
if BASE_PATH and not BASE_PATH.startswith("/"):
    BASE_PATH = "/" + BASE_PATH
BASE_PATH = BASE_PATH.rstrip("/")
POEM = load_poem()
QUESTIONS = load_questions()
COLLAB = CONFIG.get("collab", {})

GAME_LOCK = threading.Lock()
GAME = {"round": 1, "phase": "pick1", "p1": None, "matches": 0,
        "solved": False, "failed": False, "last": None}

QUIZ_LOCK = threading.Lock()
QUIZ = {"index": 0, "answers": {}}  # index -> (correct, expected)


def collab_rounds():
    return int(COLLAB.get("rounds", 3))


def collab_needed():
    return int(COLLAB.get("needed", 2))


CHOICE_COLORS = ["#e74c3c", "#3498db", "#27ae60", "#f1c40f", "#9b59b6", "#e67e22"]


def collab_choices():
    choices = COLLAB.get("choices")
    if choices:
        return choices
    return [{"name": name, "color": CHOICE_COLORS[i % len(CHOICE_COLORS)]}
            for i, name in enumerate(["Red", "Blue", "Green", "Yellow"])]


def collab_choice_name(n):
    choices = collab_choices()
    if 1 <= n <= len(choices):
        return "%d · %s" % (n, choices[n - 1].get("name", n))
    return str(n)


def collab_reset():
    with GAME_LOCK:
        GAME.update({"round": 1, "phase": "pick1", "p1": None, "matches": 0,
                     "solved": False, "failed": False, "last": None})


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
       font-size: 17px; background: #dce9f5;
       background-image: linear-gradient(135deg, #f7fbff 0%, #dce9f5 55%, #cfdff0 100%);
       color: #1d3b53; margin: 0; padding: 24px 16px; line-height: 1.47;
       -webkit-font-smoothing: antialiased; }
main { max-width: 640px; margin: 24px auto; background: #ffffff;
       border: 1px solid #9fb9d0; border-radius: 18px; text-align: center;
       box-shadow: 0 8px 24px rgba(38,84,124,0.25); overflow: hidden; }
.app-header { background: #2f96d8;
              background-image: linear-gradient(#69c6f2 0%, #2f96d8 48%, #1476bb 52%, #45a8e2 100%);
              border-bottom: 1px solid #0f5f92; padding: 16px 24px 22px; text-align: center; }
.window-dots { height: 24px; line-height: 24px; letter-spacing: 8px;
               font-size: 24px; text-align: left; text-shadow: 0 1px 1px rgba(0,0,0,0.3); }
.window-dots span { display: inline-block; width: 20px; text-align: center; }
.dot-red { color: #ff5f57; }
.dot-yellow { color: #febc2e; }
.dot-green { color: #28c840; }
h1 { font-size: 30px; line-height: 1.15; font-weight: 700; letter-spacing: -0.02em;
     margin: 8px 0 0; color: #ffffff; text-shadow: 0 1px 2px rgba(0,0,0,0.3); }
.app-content { padding: 28px 32px 20px; background: #ffffff;
               background-image: linear-gradient(#ffffff, #f4f8fc); }
h2 { font-size: 21px; font-weight: 700; letter-spacing: -0.01em;
     color: #174d78; margin: 28px 0 12px; }
p { margin: 0 0 16px; }
a { color: #006fc4; text-decoration: none; }
a:hover { text-decoration: underline; }
nav { margin: 20px 0 8px; text-align: center; }
nav a, button, input[type=submit] { display: inline-block; margin: 6px 8px 6px 0;
        padding: 12px 24px; background: #1679bd;
        background-image: linear-gradient(#67c3f2 0%, #2b96d8 48%, #1474b8 52%, #3b9cd8 100%);
        color: #ffffff; border: 1px solid #0e5f96; border-radius: 12px;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 2px 4px rgba(0,0,0,0.25);
        font-size: 17px; font-weight: 600; font-family: inherit;
        text-decoration: none; text-shadow: 0 1px 1px rgba(0,0,0,0.35); cursor: pointer; }
nav a:hover, button:hover, input[type=submit]:hover { background: #238dcd;
        background-image: linear-gradient(#83d2f5 0%, #43a9e2 48%, #237fbd 52%, #55ade2 100%);
        text-decoration: none; }
nav a.btn-game { background: #1679bd;
        background-image: linear-gradient(#67c3f2 0%, #2b96d8 48%, #1474b8 52%, #3b9cd8 100%);
        border-color: #0e5f96; }
nav a.btn-game:hover { background: #238dcd; }
nav a.btn-result { background: #2e9e44;
        background-image: linear-gradient(#83d77a 0%, #45b455 48%, #238438 52%, #55bd62 100%);
        border-color: #1c6b31; }
nav a.btn-result:hover { background: #3aab50;
        background-image: linear-gradient(#98e18f 0%, #5cc36b 48%, #2f9142 52%, #6bca77 100%); }
nav.button-column a { display: block; margin: 12px auto; max-width: 340px; }
.welcome-pic { text-align: center; margin: 8px 0 24px; }
.welcome-pic img { width: 240px; height: 180px; aspect-ratio: 4 / 3; object-fit: contain;
        background: #ffffff; border: 5px solid #ffffff; outline: 1px solid #b7c9dc; border-radius: 14px;
        box-shadow: 0 4px 12px rgba(38,84,124,0.25); }
.intro { white-space: pre-line; color: #174d78; font-size: 20px;
         font-weight: 600; line-height: 1.45; margin: 20px 0; }
.poem { white-space: pre-line; font-family: 'New York', Georgia, 'Times New Roman', serif;
        font-size: 19px; font-style: italic; line-height: 1.6; padding: 20px;
        background: #fffdf2; border: 1px solid #e4d7a8; border-radius: 12px; color: #4b3d22; }
.poem h2 { font-style: normal; color: #7a5b16; }
.progress { text-align: center; font-weight: 700; font-size: 15px; color: #175d8d;
            background: #e3f1fb; background-image: linear-gradient(#f5fbff, #d7eaf8);
            border: 1px solid #b4d3e8; border-radius: 980px; padding: 8px 16px; margin: 0 0 24px; }
.question { border-top: 2px solid #d5e3ee; padding: 20px 0 8px; }
.question p { margin: 0 0 16px; font-weight: 700; font-size: 19px; color: #173f5f; }
.option-link { display: block; background: #eef6fc; border: 1px solid #c4d8e8;
               border-left: 6px solid #4a90e2; border-radius: 10px; padding: 14px 18px;
               margin: 12px 0; text-decoration: none; color: #173f5f; font-size: 17px;
               font-weight: 500; text-align: center; box-shadow: 0 2px 3px rgba(38,84,124,0.15); }
.option-link:hover { background: #dceefb; text-decoration: none; }
.choice-a { background: #eaf4ff; border-left-color: #4a90e2; }
.choice-b { background: #edf8ed; border-left-color: #5cb85c; }
.choice-c { background: #fff5e5; border-left-color: #f0ad4e; }
.choice-d { background: #f5eefb; border-left-color: #9b59b6; }
.color-choice { border: 2px solid #ffffff; border-color: rgba(255,255,255,0.85);
        color: #ffffff; text-shadow: 0 1px 2px rgba(0,0,0,0.45);
        background-image: linear-gradient(rgba(255,255,255,0.4), rgba(255,255,255,0.05) 52%, rgba(0,0,0,0.14));
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 2px 4px rgba(0,0,0,0.25); }
.color-choice:hover { background-image: linear-gradient(rgba(255,255,255,0.55), rgba(255,255,255,0.1) 52%, rgba(0,0,0,0.1)); }
input[type=text], input[type=number] { width: 100%; padding: 12px 14px; font-size: 17px;
        font-family: inherit; border: 1px solid #9fb9d0; border-radius: 10px; margin: 8px 0 16px;
        text-align: center; background: #ffffff; color: #1d3b53;
        box-shadow: inset 0 1px 3px rgba(38,84,124,0.12); }
input[type=text]:focus, input[type=number]:focus { outline: none; border-color: #2f96d8;
        box-shadow: 0 0 0 3px rgba(47,150,216,0.25); }
button, input[type=submit] { margin-top: 8px; }
label { font-weight: 600; color: #174d78; }
.correct { color: #237a3b; font-weight: 700; }
.wrong { color: #c62b35; font-weight: 700; }
.feedback { text-align: center; padding: 12px; background: #f4f9fd;
            border: 1px solid #d5e3ee; border-radius: 12px; }
.feedback img { width: 112px; height: 112px; background: #ffffff;
        border: 4px solid #ffffff; outline: 1px solid #b7c9dc; border-radius: 14px;
        box-shadow: 0 3px 8px rgba(38,84,124,0.2); }
.feedback p { font-size: 19px; }
.gift-card { background: #175d9c;
             background-image: linear-gradient(135deg, #2f96d8, #174f86 70%, #103b67);
             color: #ffffff; border: 2px solid #f2cf5b; border-radius: 18px;
             padding: 30px 26px; text-align: center; margin: 24px 0;
             box-shadow: 0 8px 24px rgba(16,59,103,0.3); }
.gift-card h2 { color: #fff7d6; margin-top: 0; text-shadow: 0 1px 2px rgba(0,0,0,0.3); }
.gift-card p { color: #e3f1fb; }
.gift-code { font-family: 'SF Mono', Menlo, Consolas, monospace; font-size: 24px;
             letter-spacing: 0.08em; background: #fffdf2; color: #174d78;
             border: 1px solid #f2cf5b; border-radius: 10px; padding: 14px; margin: 20px 0 12px;
             box-shadow: inset 0 1px 3px rgba(38,84,124,0.15); }
.gift-card .small { color: #d5e8f7; }
.symbols { font-size: 40px; letter-spacing: 0.2em; text-align: center; padding: 16px 0; }
.mapping { font-size: 21px; text-align: center; list-style: none; padding: 0; }
.mapping li { padding: 8px 0; }
.attempts { display: inline-block; text-align: center; font-weight: 700; color: #175d8d;
            background: #e3f1fb; border: 1px solid #b4d3e8; border-radius: 980px; padding: 7px 14px; }
.disappointed { text-align: center; }
.disappointed img { width: 200px; max-width: 80%; background: #ffffff;
        border: 4px solid #ffffff; outline: 1px solid #b7c9dc; border-radius: 14px; }
.small { font-size: 13px; color: #5f7d92; }
@media (max-width: 640px) {
  body { padding: 0; }
  main { margin: 0; max-width: none; border-radius: 0; box-shadow: none; }
  .app-header { padding: 14px 18px 18px; }
  h1 { font-size: 26px; }
  .app-content { padding: 24px 18px 18px; }
}
"""


def page(title, body):
    footer = "<p class='small' style='text-align:center'>&mdash; poem-quiz-lock v%s &mdash;</p>" % APP_VERSION
    if BASE_PATH:
        base_path = html.escape(BASE_PATH)
        for attribute in ("href", "src", "action"):
            body = body.replace(attribute + "='/", attribute + "='" + base_path + "/")
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>%s</title><style>%s</style></head><body><center><main align='center'>"
            "<div class='app-header'><div class='window-dots' aria-hidden='true'>"
            "<span class='dot-red'>&bull;</span><span class='dot-yellow'>&bull;</span>"
            "<span class='dot-green'>&bull;</span></div><h1>%s</h1></div>"
            "<div class='app-content'>%s%s</div></main></center></body></html>") % (
        html.escape(title), STYLE, html.escape(title), body, footer)


def progress_line(text):
    return "<p class='progress'>%s</p>" % text


def welcome_page():
    welcome = CONFIG.get("welcome", {})
    name = welcome.get("name", "")
    title = "Welcome%s!" % (", " + name if name else "")
    body = ("<div class='welcome-pic'><img src='/picture' alt='Welcome picture' width='240' height='180'></div>"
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
            parts.append("<a class='option-link choice-%s' href='/quiz/answer?q=%d&a=%s'>%s. %s</a>"
                         % (letter.lower(), index + 1, letter, letter, html.escape(text)))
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
            "<nav class='button-column'><a class='btn-game' href='/collab'>Play the extra 2-player game &rarr;</a><br>"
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
             "<p><strong>Match Minds</strong> &mdash; %d rounds on this one screen. "
             "Player 1 secretly picks a color, then Player 2 tries to pick the "
             "<strong>same</strong> color. Match in at least %d of %d rounds to win. "
             "Talk between rounds to build a shared language!</p>"
             "<nav><a href='/collab/round/1/p1'>Start game &rarr;</a></nav>"
             % (html.escape(COLLAB.get("intro", "")), collab_rounds(),
                collab_needed(), collab_rounds()))
    return body


def collab_lobby_page(note=""):
    return page("Step 3: The Collab Game", collab_lobby_body(note))


def collab_choice_links(player, round_no):
    parts = []
    for i, choice in enumerate(collab_choices()):
        n = i + 1
        name = html.escape(str(choice.get("name", n)))
        color = html.escape(str(choice.get("color", CHOICE_COLORS[i % len(CHOICE_COLORS)])))
        parts.append(
            "<a class='option-link color-choice' "
            "href='/collab/round/%d/p%d/pick/%d' "
            "style='background-color: %s; color: #ffffff;'>"
            "<strong>%d</strong> &middot; %s</a>"
            % (round_no, player, n, color, n, name))
    return "".join(parts)


def collab_turn_page(note=""):
    with GAME_LOCK:
        solved = GAME["solved"]
        failed = GAME["failed"]
        phase = GAME["phase"]
        round_no = GAME["round"]
        matches = GAME["matches"]
        has_result = GAME["last"] is not None
    if solved:
        return gift_card_page()
    if failed:
        return disappointment_page()
    if phase == "reveal" and has_result:
        return collab_reveal_page()
    parts = []
    if note:
        parts.append("<p class='small'>%s</p>" % html.escape(note))
    parts.append("<p class='attempts'>Round %d of %d &mdash; matches so far: %d</p>"
                 % (round_no, collab_rounds(), matches))
    if phase == "pick1":
        parts.append("<h2>Player 1 &mdash; Player 2, look away!</h2>"
                     "<p>Pick a color <strong>secretly</strong>:</p>")
        parts.append(collab_choice_links(1, round_no))
    else:
        parts.append("<h2>Player 2 &mdash; over to you!</h2>"
                     "<p>Choose the color you think Player 1 picked:</p>")
        parts.append(collab_choice_links(2, round_no))
    parts.append("<nav><a href='/collab'>Back to game info</a></nav>")
    return page("Match Minds — Round %d" % round_no, "".join(parts))


def collab_pick(player_text, choice_text, round_text):
    try:
        player = int(player_text)
        choice = int(choice_text)
        r = int(round_text)
    except (TypeError, ValueError):
        return collab_turn_page("That game link is invalid. Please use the current choices below.")
    action = "stale"
    round_no = r
    with GAME_LOCK:
        phase = GAME["phase"]
        expected_player = 1 if phase == "pick1" else 2 if phase == "pick2" else 0
        if (not GAME["solved"] and not GAME["failed"]
                and r == GAME["round"] and player == expected_player
                and 1 <= choice <= len(collab_choices())):
            round_no = GAME["round"]
            if player == 1:
                GAME["p1"] = choice
                GAME["phase"] = "pick2"
                action = "pass2"
            else:
                p1 = GAME["p1"]
                match = (choice == p1)
                if match:
                    GAME["matches"] += 1
                GAME["last"] = (p1, choice, match)
                if round_no >= collab_rounds():
                    if GAME["matches"] >= collab_needed():
                        GAME["solved"] = True
                        action = "win"
                    else:
                        GAME["failed"] = True
                        action = "fail"
                else:
                    GAME["phase"] = "reveal"
                    action = "reveal"
    if action == "stale":
        return collab_turn_page("That choice was from an earlier step. Please use the current choices below.")
    if action == "pass2":
        body = ("<h2>Player 1 has picked!</h2>"
                "<p>Pass the screen to Player 2. Player 1, look away!</p>"
                "<nav><a href='/collab/round/%d/p2'>Show Player 2's choices &rarr;</a></nav>"
                % round_no)
        return page("Match Minds — Round %d" % round_no, body)
    if action == "win":
        return gift_card_page()
    if action == "fail":
        return disappointment_page()
    return collab_reveal_page()


def collab_reveal_page():
    with GAME_LOCK:
        round_no = GAME["round"]
        p1, p2, match = GAME["last"]
        matches = GAME["matches"]
    result = "MATCH!" if match else "No match."
    body = ("<h2>Round %d: %s</h2>"
            "<p>Player 1 picked <strong>%s</strong>, Player 2 picked <strong>%s</strong>.</p>"
            "<p class='attempts'>Matches so far: %d of %d rounds</p>"
            "<nav><a href='/collab/round/%d/p1'>Next round &rarr;</a></nav>"
            % (round_no, result, html.escape(collab_choice_name(p1)),
               html.escape(collab_choice_name(p2)), matches, collab_rounds(),
               round_no + 1))
    return page("Match Minds — Round %d" % round_no, body)


def collab_show_page(round_text, player_text):
    try:
        r = int(round_text)
        player = int(player_text)
    except (TypeError, ValueError):
        return collab_turn_page("That game link is invalid. Please use the current page below.")
    note = ""
    with GAME_LOCK:
        phase = GAME["phase"]
        current_round = GAME["round"]
        if (phase == "reveal" and player == 1 and r == current_round + 1
                and current_round < collab_rounds()):
            GAME["round"] = r
            GAME["phase"] = "pick1"
            GAME["p1"] = None
            GAME["last"] = None
        else:
            expected_player = 1 if phase == "pick1" else 2 if phase == "pick2" else 0
            if r != current_round or player != expected_player:
                note = "That link is from an earlier step. Please use the current page below."
    return collab_turn_page(note)


def collab_next_page(round_text):
    return collab_show_page(round_text, 1)


def collab_end_options():
    return ("<nav class='button-column'>"
            "<a class='btn-game' href='/collab/restart'>Play the game again &rarr;</a><br>"
            "<a class='btn-result' href='/collab/result'>Go to result &rarr;</a><br>"
            "<a href='/quiz/restart'>Play the quiz again &rarr;</a><br>"
            "<a href='/'>Back to start &rarr;</a></nav>")


def disappointment_page():
    body = ("<div class='disappointed'>"
            "<img src='/disappointment.gif' alt='A sad face shedding a tear'>"
            "</div>"
            "<p>Not enough matches&hellip; the gift stays locked. Or does it?</p>")
    body += collab_end_options()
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
            % (html.escape(card["title"]), html.escape(card["message"]), html.escape(gift_code())))
    body += collab_end_options()
    return page("Your gift!", body)


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "Thu, 01 Jan 1970 00:00:00 GMT")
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

    def _request_path(self):
        path = urlparse(self.path).path
        if BASE_PATH:
            if path == BASE_PATH:
                return "/"
            if path.startswith(BASE_PATH + "/"):
                return path[len(BASE_PATH):]
        return path

    def do_GET(self):
        path = self._request_path()
        if path.startswith(("/quiz", "/collab")):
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
        elif path.startswith("/collab/round/"):
            match = re.fullmatch(r"/collab/round/(\d+)/p([12])(?:/pick/(\d+))?", path)
            if match is None:
                self._send(page("Not found", "<p>Game page not found.</p>"), 404)
            else:
                round_no, player, choice = match.groups()
                if choice is None:
                    self._send(collab_show_page(round_no, player))
                else:
                    self._send(collab_pick(player, choice, round_no))
        elif path == "/collab/turn":
            query = parse_qs(urlparse(self.path).query)
            round_no = (query.get("r") or [""])[0]
            if round_no:
                self._send(collab_show_page(round_no, 2))
            else:
                self._send(collab_turn_page())
        elif path == "/collab/pick":
            query = parse_qs(urlparse(self.path).query)
            self._send(collab_pick((query.get("p") or [""])[0],
                                   (query.get("c") or [""])[0],
                                   (query.get("r") or [""])[0]))
        elif path == "/collab/next":
            query = parse_qs(urlparse(self.path).query)
            self._send(collab_next_page((query.get("r") or [""])[0]))
        elif path == "/collab/restart":
            collab_reset()
            self._send(collab_turn_page())
        elif path == "/collab/reset":
            collab_reset()
            self._send(collab_lobby_page("New game — good luck!"))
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
        path = self._request_path()
        if path.startswith("/quiz"):
            print("POST %s" % self.path, flush=True)
        form = self._read_form()
        if path == "/quiz/answer":
            self._send(quiz_answer((form.get("q") or [""])[0],
                                   (form.get("answer") or [""])[0]))
        elif path == "/collab/reset":
            collab_reset()
            self._send(collab_lobby_page("New game — good luck!"))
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
    print("Open http://localhost:%d%s/ in a browser on the Pi (e.g. Dillo)." % (port, BASE_PATH))
    print("Questions loaded: %d" % len(QUESTIONS))
    print("Feedback GIFs in %s/: correct=%d incorrect=%d"
          % (quiz_gifs_folder(), len(feedback_gifs("correct")), len(feedback_gifs("incorrect"))))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
