#!/usr/bin/env python3
"""Poem, quiz and lock-key web app for Raspberry Pi 1 Model B.

Pure Python 3 standard library: nothing to install, low memory footprint.
Run:  python3 app.py
Open: http://<pi-address>:8080

Flow: welcome page -> poem -> quiz -> lock key -> gift card.
"""

import csv
import html
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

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


def load_questions():
    questions = []
    with open(os.path.join(BASE_DIR, "questions.csv"), newline="", encoding="utf-8") as f:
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


CONFIG = load_config()
POEM = load_poem()
QUESTIONS = load_questions()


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


def grade_quiz(form):
    """Return (results, score). results: list of (question, given, correct, expected)."""
    results = []
    score = 0
    for i, q in enumerate(QUESTIONS):
        given = (form.get("q%d" % i) or [""])[0].strip()
        if q["type"] == "mc":
            correct = given.upper() == q["answer"].upper()
            expected = "%s. %s" % (q["answer"].upper(), q["options"].get(q["answer"].upper(), ""))
        else:
            correct = open_answer_correct(q["answer"], given)
            expected = q["answer"]
        if correct:
            score += 1
        results.append((q, given, correct, expected))
    return results, score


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
body { font-family: Georgia, 'Times New Roman', serif; background: #f4efe6; color: #2b2b2b;
       margin: 0; padding: 1em; line-height: 1.6; }
main { max-width: 34em; margin: 0 auto; background: #fffdf8; border: 1px solid #e0d7c3;
       border-radius: 12px; padding: 1.5em; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }
h1 { font-size: 1.6em; margin-top: 0; color: #6b4f2a; }
h2 { font-size: 1.2em; color: #6b4f2a; }
a { color: #6b4f2a; }
nav a { display: inline-block; margin: 0.3em 0.6em 0.3em 0; padding: 0.5em 1em;
        background: #6b4f2a; color: #fff; text-decoration: none; border-radius: 8px; }
.welcome-pic { text-align: center; margin: 0.5em 0 1em; }
.welcome-pic img { max-width: 220px; width: 55%; height: auto; }
.intro { white-space: pre-line; }
.poem { white-space: pre-line; font-style: italic; padding: 0.5em 0; }
.poem h2 { font-style: normal; }
.key-number { font-size: 1.4em; font-weight: bold; background: #f0e6d2; border: 1px dashed #6b4f2a;
              border-radius: 8px; padding: 0.6em; text-align: center; margin: 1em 0; }
.question { border-top: 1px solid #e0d7c3; padding: 1em 0 0.5em; }
.question p { margin: 0 0 0.5em; font-weight: bold; }
label.option { display: block; font-weight: normal; padding: 0.25em 0; cursor: pointer; }
input[type=text], input[type=number] { width: 100%; padding: 0.5em; font-size: 1em;
        border: 1px solid #c9bda3; border-radius: 6px; margin: 0.3em 0; }
button, input[type=submit] { background: #6b4f2a; color: #fff; border: none; border-radius: 8px;
        padding: 0.7em 1.5em; font-size: 1em; cursor: pointer; margin-top: 0.8em; }
.correct { color: #2e7d32; } .wrong { color: #b71c1c; }
.gift-card { border: 2px solid #6b4f2a; border-radius: 12px; padding: 1.5em; text-align: center;
             background: linear-gradient(135deg, #fff8e7, #f3e5c0); margin-top: 1em; }
.gift-code { font-family: monospace; font-size: 1.5em; letter-spacing: 0.1em;
             background: #fff; border: 1px dashed #6b4f2a; border-radius: 8px;
             padding: 0.5em; margin: 0.8em 0; }
.small { font-size: 0.85em; color: #777; }
"""


def page(title, body):
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<title>%s</title><style>%s</style></head><body><main>"
            "<h1>%s</h1>%s</main></body></html>") % (
        html.escape(title), STYLE, html.escape(title), body)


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
            "<p>Write down this number &mdash; you will need it for the lock:</p>"
            "<div class='key-number'>Poem key number: %d</div>"
            "<nav><a href='/quiz'>Continue to the quiz &rarr;</a></nav>"
            % (render_markdown(POEM), CONFIG["poem_key_number"]))
    return page("Step 1: The Poem", body)


def quiz_page():
    parts = ["<form method='post' action='/quiz'>"]
    for i, q in enumerate(QUESTIONS):
        parts.append("<div class='question'><p>%d. %s</p>" % (i + 1, html.escape(q["question"])))
        if q["type"] == "mc":
            for letter in ("A", "B", "C", "D"):
                text = q["options"].get(letter)
                if not text:
                    continue
                parts.append(
                    "<label class='option'><input type='radio' name='q%d' value='%s' required> "
                    "%s. %s</label>" % (i, letter, letter, html.escape(text)))
        else:
            parts.append("<input type='text' name='q%d' placeholder='Your answer...' required>" % i)
        parts.append("</div>")
    parts.append("<input type='submit' value='Finish quiz'>")
    parts.append("</form>")
    return page("Step 2: The Quiz", "".join(parts))


def lock_form(error=""):
    parts = []
    if error:
        parts.append("<p class='wrong'>%s</p>" % html.escape(error))
    parts.append(
        "<form method='post' action='/lock'>"
        "<label>Poem key number<br><input type='number' name='poem_number' required></label>"
        "<label>Quiz key number<br><input type='number' name='quiz_number' required></label>"
        "<input type='submit' value='Unlock'>"
        "</form>")
    return "".join(parts)


def quiz_result_page(form):
    results, score = grade_quiz(form)
    parts = ["<p>You answered <strong>%d of %d</strong> correctly.</p>" % (score, len(QUESTIONS))]
    for i, (q, given, correct, expected) in enumerate(results):
        cls = "correct" if correct else "wrong"
        mark = "&#10003;" if correct else "&#10007;"
        parts.append("<div class='question'><p class='%s'>%s %d. %s</p>" % (cls, mark, i + 1, html.escape(q["question"])))
        if not correct:
            parts.append("<p class='small'>Expected answer: %s</p>" % html.escape(expected))
        parts.append("</div>")
    parts.append("<p>Write down this number &mdash; you will need it for the lock:</p>"
                 "<div class='key-number'>Quiz key number: %d</div>"
                 % CONFIG["quiz_key_number"])
    parts.append("<h2>Step 3: The Lock Key</h2>"
                 "<p>Enter both numbers you wrote down to unlock your gift.</p>")
    parts.append(lock_form())
    return page("Quiz result", "".join(parts))


def lock_page(error=""):
    body = ("<p>Enter the key numbers you collected from the poem and the quiz.</p>"
            + lock_form(error))
    return page("Step 3: The Lock Key", body)


def gift_card_page():
    card = CONFIG["gift_card"]
    body = ("<p>The lock clicks open. Congratulations!</p>"
            "<div class='gift-card'>"
            "<h2>%s</h2>"
            "<p>%s</p>"
            "<div class='gift-code'>%s</div>"
            "<p class='small'>Show this code to claim your gift.</p>"
            "</div>"
            "<nav><a href='/'>Back to start</a></nav>"
            % (html.escape(card["title"]), html.escape(card["message"]), html.escape(card["code"])))
    return page("Unlocked!", body)


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_picture(self):
        name = os.path.basename(CONFIG.get("welcome", {}).get("picture", ""))
        ext = os.path.splitext(name)[1].lower()
        full = os.path.join(BASE_DIR, name)
        if not name or ext not in CONTENT_TYPES or not os.path.isfile(full):
            self.send_error(404, "Picture not found")
            return
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES[ext])
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_form(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8")
        return parse_qs(raw)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self._send(welcome_page())
        elif path == "/picture":
            self._send_picture()
        elif path == "/poem":
            self._send(poem_page())
        elif path == "/quiz":
            self._send(quiz_page())
        elif path == "/lock":
            self._send(lock_page())
        else:
            self._send(page("Not found", "<p>Page not found.</p><nav><a href='/'>Home</a></nav>"), 404)

    def do_POST(self):
        path = urlparse(self.path).path
        form = self._read_form()
        if path == "/quiz":
            self._send(quiz_result_page(form))
        elif path == "/lock":
            poem_number = (form.get("poem_number") or [""])[0].strip()
            quiz_number = (form.get("quiz_number") or [""])[0].strip()
            if (poem_number == str(CONFIG["poem_key_number"])
                    and quiz_number == str(CONFIG["quiz_key_number"])):
                self._send(gift_card_page())
            else:
                self._send(lock_page("Those numbers do not unlock the lock. Try again."))
        else:
            self._send(page("Not found", "<p>Page not found.</p>"), 404)

    def log_message(self, fmt, *args):
        pass  # keep the Pi's log quiet and save CPU


def main():
    port = int(CONFIG.get("port", 8080))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("Serving on port %d. Open http://<this-pi>: %d in a browser." % (port, port))
    print("Questions loaded: %d" % len(QUESTIONS))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
