# app.py: the whole backend. Run:  python app.py --init   (once), then  python app.py
import os, re, sys, io, wave, sqlite3, threading, datetime
import requests
from flask import Flask, request, render_template, redirect, url_for, jsonify, g, send_file, abort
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

PICTURES = ["cat", "bear", "rabbit", "panda", "frog", "penguin", "fox", "owl"]   # drawn in static/pictures.svg

def upgrade_db():
    """Add columns that an older ward.db doesn't have yet. Beds and notes are kept."""
    if not os.path.exists(DB_PATH):
        return
    con = sqlite3.connect(DB_PATH)
    def columns(table):
        return [c[1] for c in con.execute(f"PRAGMA table_info({table})")]
    if columns("beds") and "icon" not in columns("beds"):
        con.execute("ALTER TABLE beds ADD COLUMN icon TEXT")
        for i, (bed_id,) in enumerate(con.execute("SELECT id FROM beds ORDER BY id").fetchall()):
            con.execute("UPDATE beds SET icon=? WHERE id=?", (PICTURES[i % len(PICTURES)], bed_id))
    for table, column in (("beds", "patient_code"), ("recordings", "patient_code"),
                          ("notes", "doctor_name"), ("notes", "nurse_heard")):
        if columns(table) and column not in columns(table):
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
    con.commit()
    con.close()

upgrade_db()                                     # runs every time the app starts

def init_db():
    upgrade_db()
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
at one bed. It may mix Tamil and English.

First write these two lines, with names in English letters:
DOCTOR NAME:
NURSE NAME:
Fill in a name only if the transcript clearly says it and clearly shows that this
person is the doctor or the nurse. Otherwise write "Not said". Never guess, and never
use the name of a patient, a relative or a doctor who is only being talked about.

Then write a short draft note in English with exactly these five headings:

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

def ask_sarvam(transcript, **options):
    """One call to the AI. Returns the note, or None if it came back empty or cut off."""
    r = requests.post(
        "https://api.sarvam.ai/v1/chat/completions",
        headers={"api-subscription-key": SARVAM_KEY},
        json={"model": "sarvam-105b",
              "messages": [{"role": "user", "content": NOTE_PROMPT.format(transcript=transcript)}],
              "temperature": 0.2, "max_tokens": 4096, **options},   # 4096 = most the Starter plan allows
        timeout=120,
    )
    r.raise_for_status()
    choice = r.json()["choices"][0]
    if choice.get("finish_reason") == "length":  # ran out of room: half a note is not safe to show
        return None
    return (choice["message"].get("content") or "").strip() or None

def draft_note(transcript):
    # The AI "thinks" before it writes, and the thinking uses up max_tokens too. If nothing
    # is left for the note, ask once more with the thinking turned off (None = off).
    note = ask_sarvam(transcript) or ask_sarvam(transcript, reasoning_effort=None)
    if not note:
        raise RuntimeError("Sarvam sent back an empty or unfinished note twice.")
    return note

def split_names(reply):
    """Take the DOCTOR NAME and NURSE NAME lines out of the AI's reply: (doctor, nurse, note)."""
    names = {"DOCTOR": None, "NURSE": None}
    lines = []
    for line in reply.splitlines():
        m = re.fullmatch(r"[\s*#-]*(DOCTOR|NURSE) NAME[\s*]*:(.*)", line, re.IGNORECASE)
        if not m:
            lines.append(line)
            continue
        name = m[2].replace("[check]", "").strip(" *.\"'")
        if name.lower() not in ("", "not said", "none said", "none", "unknown", "not mentioned", "n/a"):
            names[m[1].upper()] = name[:80]
    return names["DOCTOR"], names["NURSE"], "\n".join(lines).strip()

def process(recording_id):
    """Runs in the background: audio -> transcript -> draft note."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rec = con.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    try:
        con.execute("UPDATE recordings SET status='processing' WHERE id=?", (recording_id,)); con.commit()
        text = rec["transcript"] or transcribe(rec["audio_path"])   # a second try reuses the transcript
        con.execute("UPDATE recordings SET transcript=? WHERE id=?", (text, recording_id)); con.commit()
        doctor, nurse, note = split_names(draft_note(text))
        con.execute("INSERT INTO notes (recording_id, draft_text, doctor_name, nurse_heard) VALUES (?, ?, ?, ?)",
                    (recording_id, note, doctor, nurse))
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
    cur = db().execute("""INSERT INTO recordings (bed_id, audio_path, patient_code)
                          VALUES (?, ?, (SELECT patient_code FROM beds WHERE id=?))""", (bed_id, path, bed_id))
    db().commit()
    start(cur.lastrowid)
    return cur.lastrowid

def start(recording_id):
    threading.Thread(target=process, args=(recording_id,), daemon=True).start()

@app.template_filter("when")
def when(stamp):
    """'2027-01-01 16:20:05' -> '01 Jan 2027, 04:20 PM'"""
    try:
        return datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").strftime("%d %b %Y, %I:%M %p")
    except (TypeError, ValueError):
        return stamp or ""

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
    bed_id = request.form.get("bed_id", "PHONE")
    if not db().execute("SELECT 1 FROM beds WHERE id=?", (bed_id,)).fetchone():
        return jsonify(ok=False, error="unknown bed"), 400
    rid = save_recording(bed_id, f.read(), "wav")
    return jsonify(ok=True, recording_id=rid)

@app.get("/")                                    # nurse home: one row per bed
def index():
    beds = db().execute("""
        SELECT b.*,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status='draft') AS drafts,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status IN ('uploaded','processing')) AS working,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id AND r.status='error') AS errors
        FROM beds b ORDER BY b.id""").fetchall()
    return render_template("index.html", beds=beds)

@app.get("/bed/<bed_id>")                        # all recordings for one bed, newest first
def bed(bed_id):
    rows = db().execute("""
        SELECT r.*, n.id AS note_id, n.draft_text, n.final_text, n.approved_by, n.approved_at,
               n.doctor_name, n.nurse_heard
        FROM recordings r LEFT JOIN notes n ON n.recording_id = r.id
        WHERE r.bed_id=? ORDER BY r.id DESC""", (bed_id,)).fetchall()
    info = db().execute("SELECT * FROM beds WHERE id=?", (bed_id,)).fetchone()
    return render_template("bed.html", bed_id=bed_id, info=info, rows=rows)

@app.get("/recording/<int:recording_id>/audio")  # the nurse plays the recording to check a draft
def audio(recording_id):
    row = db().execute("SELECT audio_path FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not row or not row["audio_path"] or not os.path.exists(row["audio_path"]):
        abort(404)                               # approved already, so the audio is gone
    with open(row["audio_path"], "rb") as f:     # read it all now: Windows can't delete a file still in use
        data = io.BytesIO(f.read())
    reply = send_file(data, mimetype="audio/wav", conditional=True)   # conditional = can jump to any second
    reply.headers["Cache-Control"] = "no-store"  # privacy: the browser must not keep a copy
    return reply

@app.post("/recording/<int:recording_id>/retry")  # "Try again" after a problem, no new recording needed
def retry(recording_id):
    # Only a recording with a problem is restarted, so a double click can't run it twice
    cur = db().execute("UPDATE recordings SET status='processing', error=NULL WHERE id=? AND status='error'", (recording_id,))
    db().commit()
    if cur.rowcount:
        start(recording_id)
    row = db().execute("SELECT bed_id FROM recordings WHERE id=?", (recording_id,)).fetchone()
    return redirect(url_for("bed", bed_id=row["bed_id"])) if row else abort(404)

@app.post("/note/<int:note_id>/approve")         # nurse saves the corrected note
def approve(note_id):
    final = request.form["final_text"].strip()
    nurse = request.form.get("nurse", "").strip() or "Nurse"
    doctor = request.form.get("doctor", "").strip() or None
    row = db().execute("""SELECT r.id, r.bed_id, r.audio_path, r.patient_code FROM notes n
                          JOIN recordings r ON r.id=n.recording_id WHERE n.id=?""", (note_id,)).fetchone()
    if row["patient_code"] and not request.form.get("code_checked"):
        return "Check the patient code against the wristband first. Go back and tick the box.", 400
    db().execute("""UPDATE notes SET final_text=?, approved_by=?, doctor_name=?, approved_at=datetime('now','localtime')
                    WHERE id=?""", (final, nurse, doctor, note_id))
    if row["audio_path"] and os.path.exists(row["audio_path"]):
        os.remove(row["audio_path"])             # privacy: audio deleted once approved
    db().execute("UPDATE recordings SET status='approved', audio_path=NULL WHERE id=?", (row["id"],))
    db().commit()
    return redirect(url_for("bed", bed_id=row["bed_id"]))

@app.get("/record")                              # phone backup recorder page
def record():
    beds = db().execute("SELECT id FROM beds ORDER BY id").fetchall()
    return render_template("record.html", beds=beds)

# ---------- manage beds ----------
def beds_page(error=None, new=None):
    beds = db().execute("""
        SELECT b.*,
               (SELECT COUNT(*) FROM recordings r WHERE r.bed_id=b.id) AS recordings
        FROM beds b ORDER BY b.id""").fetchall()
    used = [b["icon"] for b in beds]
    free = [p for p in PICTURES if p not in used] or PICTURES
    new = new or {"icon": free[0]}               # suggest a picture no other bed has
    return render_template("beds.html", beds=beds, error=error, new=new, pictures=PICTURES), (400 if error else 200)

def bed_form():
    """The form's fields, without stray spaces. Bed names and patient codes are always capitals."""
    icon = request.form.get("icon")
    return {"id": request.form.get("id", "").strip().upper(),
            "ward": request.form.get("ward", "").strip(),
            "label": request.form.get("label", "").strip(),
            "icon": icon if icon in PICTURES else PICTURES[0],
            "patient_code": request.form.get("patient_code", "").strip().upper() or None}

def code_problem(code, bed_id):
    """Why this patient code can't be used on this bed, or None if it is fine."""
    if not code:
        return None                              # a bed may have no code
    if not re.fullmatch(r"[A-Z0-9_-]{1,20}", code):
        return "Use only letters A-Z, numbers, - and _ in the patient code (up to 20), for example P-014."
    other = db().execute("SELECT id FROM beds WHERE patient_code=? AND id<>?", (code, bed_id)).fetchone()
    return f"Patient code {code} is already on {other['id']}. Each patient needs their own code." if other else None

@app.get("/beds")
def manage_beds():
    return beds_page()

@app.post("/beds/add")
def add_bed():
    new = bed_form()
    # The name is used in audio file names and web addresses, so keep it simple
    if not re.fullmatch(r"[A-Z0-9_-]{1,20}", new["id"]):
        return beds_page("Use only letters A-Z, numbers, - and _ in the bed name (up to 20), for example BED-09.", new)
    if not new["ward"]:
        return beds_page("Please enter a ward.", new)
    if problem := code_problem(new["patient_code"], new["id"]):
        return beds_page(problem, new)
    try:
        db().execute("""INSERT INTO beds (id, ward, label, icon, patient_code)
                        VALUES (:id, :ward, :label, :icon, :patient_code)""", new)
    except sqlite3.IntegrityError:               # id is the PRIMARY KEY, so no duplicates
        return beds_page(f"{new['id']} already exists.", new)
    db().commit()
    return redirect(url_for("manage_beds"))

@app.post("/beds/edit")                          # everything but the name, which links recordings and the bed box
def edit_bed():
    bed = {**bed_form(), "id": request.form.get("id", "")}
    if not bed["ward"]:
        return beds_page("The ward can't be empty. Nothing was changed.")
    if problem := code_problem(bed["patient_code"], bed["id"]):
        return beds_page(problem + " Nothing was changed.")
    cur = db().execute("""UPDATE beds SET ward=:ward, label=:label, icon=:icon, patient_code=:patient_code
                          WHERE id=:id""", bed)
    db().commit()
    if not cur.rowcount:
        return beds_page("That bed no longer exists.")
    return redirect(url_for("manage_beds"))

@app.post("/beds/delete")
def delete_bed():
    bed_id = request.form.get("id", "")
    # One statement checks and deletes, so a recording can't slip in between
    cur = db().execute("""DELETE FROM beds WHERE id=?
                          AND NOT EXISTS (SELECT 1 FROM recordings WHERE bed_id=beds.id)""", (bed_id,))
    db().commit()
    if not cur.rowcount and db().execute("SELECT 1 FROM beds WHERE id=?", (bed_id,)).fetchone():
        return beds_page(f"{bed_id} has recordings, so it can't be deleted.")
    return redirect(url_for("manage_beds"))

if __name__ == "__main__":
    if "--init" in sys.argv:
        init_db()
    else:
        app.run(host="0.0.0.0", port=5000, debug=True)   # 0.0.0.0 = reachable from the box
