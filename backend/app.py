# app.py: the whole backend. Run:  python app.py --init   (once), then  python app.py
import os, sys, io, wave, sqlite3, threading, datetime
import requests
from flask import Flask, request, render_template, redirect, url_for, jsonify, g
from dotenv import load_dotenv

os.chdir(os.path.dirname(os.path.abspath(__file__)))  # work from backend/, also when started by VS Code's Run button
load_dotenv(".env", encoding="utf-8-sig")        # reads SARVAM_API_KEY; utf-8-sig copes with Notepad's BOM
SARVAM_KEY = os.environ.get("SARVAM_API_KEY", "")
DB_PATH = "ward.db"
AUDIO_DIR = "recordings"
CHUNK_SECONDS = 25                               # Sarvam REST takes up to 30 s per call
os.makedirs(AUDIO_DIR, exist_ok=True)

app = Flask(__name__)

# ---------- database helpers ----------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row           # rows behave like dicts
    return g.db

@app.teardown_appcontext
def close_db(_):
    if "db" in g:
        g.db.close()

def init_db():
    con = sqlite3.connect(DB_PATH)
    with open("schema.sql", encoding="utf-8") as f:
        con.executescript(f.read())
    con.close()
    print("Database ready:", DB_PATH)

# ---------- AI steps ----------
def split_wav(path, seconds=CHUNK_SECONDS):
    """Cut a WAV file into pieces of at most `seconds`, returned as WAV bytes."""
    pieces = []
    with wave.open(path, "rb") as w:
        params = w.getparams()
        frames_per_piece = w.getframerate() * seconds
        while True:
            frames = w.readframes(frames_per_piece)
            if not frames:
                break
            buf = io.BytesIO()
            with wave.open(buf, "wb") as out:
                out.setparams(params)
                out.writeframes(frames)
            pieces.append(buf.getvalue())
    return pieces

def transcribe(path):
    texts = []
    for i, piece in enumerate(split_wav(path)):
        r = requests.post(
            "https://api.sarvam.ai/speech-to-text",
            headers={"api-subscription-key": SARVAM_KEY},
            files={"file": (f"piece{i}.wav", piece, "audio/wav")},
            data={"model": "saaras:v4", "mode": "codemix"},  # also try "transcribe"
            timeout=60,
        )
        r.raise_for_status()
        texts.append(r.json().get("transcript", ""))
    return " ".join(texts).strip()

NOTE_PROMPT = """You help a ward nurse. Below is a transcript of a doctor's ward round
at one bed. It may mix Tamil and English. Write a short draft note in English with
exactly these five headings:

FINDINGS:
MEDICINE CHANGES:
NURSE TASKS (with times):
TESTS ORDERED:
FOLLOW-UP:

Rules: use only what is in the transcript. Never add a medicine, dose or test that
was not said. Write "None said" under a heading with nothing. If a word or dose is
unclear, write it followed by [check]. Use short bullet points.

Transcript:
{transcript}"""

def draft_note(transcript):
    r = requests.post(
        "https://api.sarvam.ai/v1/chat/completions",
        headers={"api-subscription-key": SARVAM_KEY},
        json={"model": "sarvam-105b",
              "messages": [{"role": "user", "content": NOTE_PROMPT.format(transcript=transcript)}],
              "temperature": 0.2, "max_tokens": 3000},
        timeout=120,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()

def process(recording_id):
    """Runs in the background: audio -> transcript -> draft note."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rec = con.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    try:
        con.execute("UPDATE recordings SET status='processing' WHERE id=?", (recording_id,)); con.commit()
        text = transcribe(rec["audio_path"])
        con.execute("UPDATE recordings SET transcript=? WHERE id=?", (text, recording_id)); con.commit()
        note = draft_note(text)
        con.execute("INSERT INTO notes (recording_id, draft_text) VALUES (?, ?)", (recording_id, note))
        con.execute("UPDATE recordings SET status='draft' WHERE id=?", (recording_id,)); con.commit()
    except Exception as e:                       # show the problem on the nurse page
        con.execute("UPDATE recordings SET status='error', error=? WHERE id=?", (str(e), recording_id)); con.commit()
    finally:
        con.close()

def save_recording(bed_id, audio_bytes, ext):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(AUDIO_DIR, f"{bed_id}_{stamp}.{ext}")
    with open(path, "wb") as f:
        f.write(audio_bytes)
    cur = db().execute("INSERT INTO recordings (bed_id, audio_path) VALUES (?, ?)", (bed_id, path))
    db().commit()
    threading.Thread(target=process, args=(cur.lastrowid,), daemon=True).start()
    return cur.lastrowid

# ---------- endpoints ----------
@app.post("/upload")                             # the bed box sends raw WAV here
def upload():
    bed_id = request.headers.get("X-Bed-Id", "")
    if not db().execute("SELECT 1 FROM beds WHERE id=?", (bed_id,)).fetchone():
        return jsonify(ok=False, error="unknown bed"), 400
    if len(request.data) < 1000:
        return jsonify(ok=False, error="audio too short"), 400
    rid = save_recording(bed_id, request.data, "wav")
    return jsonify(ok=True, recording_id=rid)

@app.post("/upload-form")                        # the phone backup page sends a WAV file here
def upload_form():
    f = request.files.get("audio")
    if not f:
        return jsonify(ok=False, error="no file"), 400
    rid = save_recording(request.form.get("bed_id", "PHONE"), f.read(), "wav")
    return jsonify(ok=True, recording_id=rid)

@app.get("/")                                    # nurse home: one row per bed
def index():
    beds = db().execute("""
        SELECT b.id, b.ward, b.label,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status='draft') AS drafts,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status IN ('uploaded','processing')) AS working,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status='error') AS errors
        FROM beds b ORDER BY b.id""").fetchall()
    return render_template("index.html", beds=beds)

@app.get("/bed/<bed_id>")                        # all recordings for one bed, newest first
def bed(bed_id):
    rows = db().execute("""
        SELECT r.*, n.id AS note_id, n.draft_text, n.final_text, n.approved_by, n.approved_at
        FROM recordings r LEFT JOIN notes n ON n.recording_id = r.id
        WHERE r.bed_id=? ORDER BY r.id DESC""", (bed_id,)).fetchall()
    return render_template("bed.html", bed_id=bed_id, rows=rows)

@app.post("/note/<int:note_id>/approve")         # nurse saves the corrected note
def approve(note_id):
    final = request.form["final_text"].strip()
    nurse = request.form.get("nurse", "").strip() or "Nurse"
    row = db().execute("""SELECT r.id, r.bed_id, r.audio_path FROM notes n
                          JOIN recordings r ON r.id=n.recording_id WHERE n.id=?""", (note_id,)).fetchone()
    db().execute("""UPDATE notes SET final_text=?, approved_by=?, approved_at=datetime('now','localtime')
                    WHERE id=?""", (final, nurse, note_id))
    if row["audio_path"] and os.path.exists(row["audio_path"]):
        os.remove(row["audio_path"])             # privacy: audio deleted once approved
    db().execute("UPDATE recordings SET status='approved', audio_path=NULL WHERE id=?", (row["id"],))
    db().commit()
    return redirect(url_for("bed", bed_id=row["bed_id"]))

@app.get("/record")                              # phone backup recorder page
def record():
    beds = db().execute("SELECT id FROM beds ORDER BY id").fetchall()
    return render_template("record.html", beds=beds)

if __name__ == "__main__":
    if "--init" in sys.argv:
        init_db()
    else:
        app.run(host="0.0.0.0", port=5000, debug=True)   # 0.0.0.0 = reachable from the box
