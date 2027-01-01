# test_app.py: checks upload -> transcript -> draft -> approve, without calling the real Sarvam.
# Run:  python test_app.py      It uses a temporary folder, so your ward.db is not touched.
import io, os, tempfile, time, wave
from unittest import mock

import app as ward


class FakeReply:
    def __init__(self, data): self.data = data
    def raise_for_status(self): pass
    def json(self): return self.data


def fake_sarvam(url, **kwargs):
    if url.endswith("/speech-to-text"):
        return FakeReply({"transcript": "காய்ச்சல் இல்லை, continue paracetamol"})
    return FakeReply({"choices": [{"message": {"content": "FINDINGS:\n- No fever"}}]})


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
            assert post.call_count == 3, post.call_count    # 2 speech calls + 1 note call

            # Backup recorder upload
            form = {"bed_id": "PHONE", "audio": (io.BytesIO(make_wav(2)), "backup.wav")}
            assert client.post("/upload-form", data=form).status_code == 200
            wait_for(client, "/bed/PHONE", "No fever")

        assert client.post("/upload", data=b"x" * 2000, headers={"X-Bed-Id": "NOPE"}).status_code == 400

        # Approving saves the note and deletes that recording
        before = [f for f in os.listdir(tmp) if f.startswith("BED-07")]
        r = client.post("/note/1/approve", data={"final_text": "Checked note", "nurse": "Test"})
        assert r.status_code == 302
        assert "Checked note" in client.get("/bed/BED-07").get_data(as_text=True)
        after = [f for f in os.listdir(tmp) if f.startswith("BED-07")]
        assert len(before) == 1 and not after, (before, after)

        for url in ("/", "/record"):
            assert client.get(url).status_code == 200
    print("All checks passed.")


if __name__ == "__main__":
    main()
