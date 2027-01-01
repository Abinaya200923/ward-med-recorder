# test_app.py: checks upload -> transcript -> draft -> approve, without calling the real Sarvam.
# Run:  python test_app.py      It uses a temporary folder, so your ward.db is not touched.
import io, os, tempfile, time, wave
from unittest import mock

from werkzeug.serving import make_server
import threading

import app as ward
import pretend_box


class FakeReply:
    def __init__(self, data): self.data = data
    def raise_for_status(self): pass
    def json(self): return self.data


def fake_sarvam(url, **kwargs):
    if url.endswith("/speech-to-text"):
        return FakeReply({"transcript": "காய்ச்சல் இல்லை, continue paracetamol"})
    return FakeReply({"choices": [{"message": {"content": "DOCTOR NAME: Dr. Kumar\n**NURSE NAME:** Not said\n\nFINDINGS:\n- No fever"}}]})


def make_wav(seconds):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000 * seconds)
    return buf.getvalue()


def wait_for(client, url, text):
    for _ in range(50):
        page = client.get(url).get_data(as_text=True)
        if text in page:
            return page
        time.sleep(0.1)
    raise AssertionError(f"{text!r} never appeared on {url}:\n{page}")


def check_manage_beds(client):
    def beds():
        con = ward.sqlite3.connect(ward.DB_PATH)
        rows = {r[0]: r[1:] for r in con.execute("SELECT id, ward, label FROM beds")}
        con.close()
        return rows

    def post(action, **form):
        return client.post(f"/beds/{action}", data=form)

    assert post("add", id=" bed-09 ", ward="Ortho ward", label="C").status_code == 302
    assert beds()["BED-09"] == ("Ortho ward", "C")
    assert "BED-09" in client.get("/").get_data(as_text=True)
    for bad in ("BED-09", "", "../x", "BED 10"):          # duplicate, empty, unsafe, space
        assert post("add", id=bad, ward="W").status_code == 400, bad
    assert post("add", id="BED-10", ward=" ").status_code == 400

    assert post("edit", id="BED-09", ward="General ward", label="D").status_code == 302
    assert beds()["BED-09"] == ("General ward", "D")
    assert post("edit", id="BED-09", ward="").status_code == 400
    assert post("edit", id="NOPE", ward="W").status_code == 400

    assert post("edit", id="BED-09", ward="W", patient_code="p-014").status_code == 400   # BED-07 has it
    assert post("edit", id="BED-09", ward="W", patient_code="P 1").status_code == 400
    # A new patient in BED-07 must not change whose code is on the old recording
    assert post("edit", id="BED-07", ward="W", icon="fox", patient_code="P-099").status_code == 302
    assert '<span class="code">P-014</span>' in client.get("/bed/BED-07").get_data(as_text=True)

    r = post("delete", id="BED-07")                         # has a recording
    assert r.status_code == 400 and "BED-07" in beds()
    for bed in ("BED-09", "BED-08"):
        assert post("delete", id=bed).status_code == 302 and bed not in beds()
    form = {"bed_id": "BED-09", "audio": (io.BytesIO(make_wav(1)), "backup.wav")}
    assert client.post("/upload-form", data=form).status_code == 400    # bed is gone
    ward.init_db()                                          # must not bring BED-08 back
    assert set(beds()) == {"BED-07", "PHONE"}, beds()


def check_old_database(tmp):
    """A ward.db from before pictures and patient codes must open with its beds and notes."""
    ward.DB_PATH = os.path.join(tmp, "old.db")
    con = ward.sqlite3.connect(ward.DB_PATH)
    con.executescript("""
        CREATE TABLE beds (id TEXT PRIMARY KEY, ward TEXT NOT NULL, label TEXT);
        CREATE TABLE recordings (id INTEGER PRIMARY KEY AUTOINCREMENT, bed_id TEXT NOT NULL,
            created_at TEXT DEFAULT 'then', audio_path TEXT, status TEXT, transcript TEXT, error TEXT);
        CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, recording_id INTEGER, draft_text TEXT,
            final_text TEXT, approved_by TEXT, approved_at TEXT);
        INSERT INTO beds VALUES ('BED-01', 'Old ward', 'Old label');
        INSERT INTO recordings (bed_id, status) VALUES ('BED-01', 'draft');
        INSERT INTO notes (recording_id, draft_text) VALUES (1, 'Old draft');""")
    con.close()
    ward.upgrade_db(); ward.upgrade_db()                    # a second start must be harmless
    client = ward.app.test_client()
    assert "Old ward" in client.get("/").get_data(as_text=True)
    assert "Old draft" in client.get("/bed/BED-01").get_data(as_text=True)
    assert client.get("/beds").status_code == 200
    assert client.post("/note/1/approve", data={"final_text": "Old note"}).status_code == 302


def check_empty_notes(client):
    """Sarvam may spend all its tokens thinking and send no note. Then the app asks again, or offers Try again."""
    sent = []
    def reply(good):
        def fake(url, **kwargs):
            if url.endswith("/speech-to-text"):
                sent.append("speech")
                return FakeReply({"transcript": "hello"})
            sent.append(kwargs["json"].get("reasoning_effort", "default"))
            if good and sent[-1] is None:
                return FakeReply({"choices": [{"finish_reason": "stop", "message": {"content": "FINDINGS:\n- Second try"}}]})
            if sent[-1] is None:
                return FakeReply({"choices": [{"finish_reason": "length", "message": {"content": "FINDINGS:\n- Half a no"}}]})
            return FakeReply({"choices": [{"finish_reason": "length", "message": {"content": None}}]})
        return fake

    with mock.patch.object(ward.requests, "post", side_effect=reply(good=False)):
        rid = client.post("/upload", data=make_wav(2), headers={"X-Bed-Id": "PHONE"}).get_json()["recording_id"]
        page = wait_for(client, "/bed/PHONE", "Try again")
        assert "Half a no" not in page and sent == ["speech", "default", None], sent
    sent.clear()
    with mock.patch.object(ward.requests, "post", side_effect=reply(good=True)):
        assert client.post(f"/recording/{rid}/retry").status_code == 302
        wait_for(client, "/bed/PHONE", "Second try")
        assert sent == ["default", None], sent               # the saved transcript was reused
        assert client.post(f"/recording/{rid}/retry").status_code == 302 and len(sent) == 2   # nothing to retry
    assert client.post("/recording/999/retry").status_code == 404
    assert client.post(f"/note/{rid}/approve", data={"final_text": "ok", "code_checked": "yes"}).status_code == 302


def check_pretend_box(client):
    """pretend_box.py must reach a real running server the way the bed box does."""
    server = make_server("127.0.0.1", 0, ward.app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with mock.patch.object(ward, "start") as start:     # save the recording, but don't call Sarvam
            wav = pretend_box.make_wav(b"\1\0" * 16000)
            assert pretend_box.send(wav, url, "BED-07")
            assert client.get(f"/recording/{start.call_args[0][0]}/audio").data == wav
            assert not pretend_box.send(wav, url, "NOPE")
            assert start.call_count == 1
    finally:
        server.shutdown()
    assert not pretend_box.send(b"", "http://127.0.0.1:9", "BED-07")     # nothing is running there


def main():
    with tempfile.TemporaryDirectory() as tmp:
        ward.DB_PATH = os.path.join(tmp, "ward.db")
        ward.AUDIO_DIR = tmp
        ward.init_db()
        client = ward.app.test_client()
        with mock.patch.object(ward.requests, "post", side_effect=fake_sarvam) as post:
            # Bed box upload: 30 s of audio must be split into two pieces
            r = client.post("/upload", data=make_wav(30), headers={"X-Bed-Id": "BED-07"})
            assert r.status_code == 200, r.data
            page = wait_for(client, "/bed/BED-07", "No fever")
            assert "காய்ச்சல்" in page, "Tamil text was lost"
            assert 'value="Dr. Kumar"' in page and "DOCTOR NAME" not in page, page
            assert post.call_count == 3, post.call_count    # 2 speech calls + 1 note call

            # Backup recorder upload
            form = {"bed_id": "PHONE", "audio": (io.BytesIO(make_wav(2)), "backup.wav")}
            assert client.post("/upload-form", data=form).status_code == 200
            wait_for(client, "/bed/PHONE", "No fever")

        assert client.post("/upload", data=b"x" * 2000, headers={"X-Bed-Id": "NOPE"}).status_code == 400

        # The nurse can play the recording, and jump to any part of it
        assert "/recording/1/audio" in page, page
        r = client.get("/recording/1/audio")
        assert r.status_code == 200 and r.data == make_wav(30) and r.headers["Cache-Control"] == "no-store"
        r = client.get("/recording/1/audio", headers={"Range": "bytes=100-199"})
        assert r.status_code == 206 and len(r.data) == 100, r.status
        assert client.get("/recording/999/audio").status_code == 404

        # Approving saves the note and deletes that recording
        before = [f for f in os.listdir(tmp) if f.startswith("BED-07")]
        assert client.post("/note/1/approve", data={"final_text": "x"}).status_code == 400   # wristband not checked
        r = client.post("/note/1/approve", data={"final_text": "Checked note", "nurse": "Test", "doctor": "Dr. Kumaran", "code_checked": "yes"})
        assert r.status_code == 302
        page = client.get("/bed/BED-07").get_data(as_text=True)
        assert "Checked note" in page and "Dr. Kumaran" in page     # the nurse's correction wins
        assert ward.split_names("NURSE NAME: Priya\nFINDINGS:\n- ok") == (None, "Priya", "FINDINGS:\n- ok")
        assert ward.when("2027-01-01 16:20:05") == "01 Jan 2027, 04:20 PM"
        after = [f for f in os.listdir(tmp) if f.startswith("BED-07")]
        assert len(before) == 1 and not after, (before, after)
        assert "/recording/1/audio" not in page and client.get("/recording/1/audio").status_code == 404

        check_manage_beds(client)
        check_empty_notes(client)
        check_pretend_box(client)

        for url in ("/", "/record", "/beds"):
            assert client.get(url).status_code == 200
        check_old_database(tmp)
    print("All checks passed.")


if __name__ == "__main__":
    main()
