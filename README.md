# Ward Med Recorder

A bedside box that records a doctor's ward round and turns it into a draft note
for the nurse to check and approve. AICTE IDEA Lab prototype.

**Role-play recordings only. Never record real patients with this prototype.**

## How it works

1. Press the button on the bed box (ESP32-S3 + INMP441 microphone) to record, and press again to stop.
2. The box sends the audio over Wi-Fi to the backend, a Python (Flask) program on the laptop.
3. The backend sends the audio to Sarvam AI for a transcript and a draft note.
4. The nurse corrects and approves the note on a web page. Approving deletes the audio.

| Folder | What is in it |
|---|---|
| `backend/` | Flask app, database layout (`schema.sql`) and web pages |
| `firmware/bed_box/` | Arduino sketch for the bed box |

## Run the backend (Windows)

Install Python 3 from https://www.python.org/downloads/ first, and tick
"Add python.exe to PATH" if the installer shows it. These commands work in both
Command Prompt and PowerShell.

First time only, starting in the folder that contains this README:

```bat
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
.venv\Scripts\python app.py --init
```

In Notepad, replace the placeholder with your Sarvam API key and save.

Every time:

```bat
cd backend
.venv\Scripts\python app.py
```

Open http://localhost:5000 for the nurse page, or http://localhost:5000/record
to record with the laptop microphone. Add, edit or delete beds at
http://localhost:5000/beds. A bed with recordings can't be deleted, and a bed's
name must match `BED_ID` in its bed box exactly.

The app picks up the doctor's and nurse's names if they are said in the
recording. The nurse can correct or add them before approving. If the bed has a
patient code, the nurse must also confirm that it matches the wristband.
The nurse can also play the recording while checking a draft, until it is approved.
An older `ward.db` is upgraded when the app starts, and its beds and notes are kept.

## Set up the bed box (Arduino IDE)

1. In `firmware/bed_box/`, copy `secrets.example.h`, name the copy `secrets.h`, and fill in your hotspot name and password.
2. Open `bed_box.ino`. Set `SERVER_URL` to the laptop's IPv4 address (run `ipconfig`) and check `BED_ID`.
3. Choose an ESP32-S3 board with Tools > PSRAM > OPI PSRAM, then upload.
4. Keep the laptop and the box on the same hotspot. If Windows Firewall asks about Python, allow it on private networks, and set the hotspot to "Private network" in Windows Wi-Fi settings. Otherwise the box can't reach the laptop.

| Part | ESP32-S3 pin |
|---|---|
| INMP441 SCK / WS / SD | 4 / 5 / 6 |
| INMP441 VDD / GND and L/R | 3V3 / GND |
| Button (other leg to GND) | 7 |
| Red LED / green LED (220 ohm each) | 15 / 16 |

## What stays off GitHub

`.gitignore` keeps these on the laptop: `backend/.env` (API key),
`firmware/bed_box/secrets.h` (Wi-Fi details), `ward.db` and `recordings/`.
If a key is ever committed by mistake, replace it with a new one in Sarvam's
dashboard. Deleting the file is not enough, because Git keeps old versions.

## Tests

From `backend`, run `.venv\Scripts\python test_app.py`. It uses a stand-in for
Sarvam, so it needs no key or internet and costs nothing. GitHub runs the same
test on Windows after each push to `backend/`, and compiles the firmware after
each push to `firmware/`. Results are in the Actions tab.
