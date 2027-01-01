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
| `firmware/step1_board/` to `step4_wifi/` | Small sketches that test one part at a time |

## Get the code and run it on Windows

Install these two first:

- **Python 3** from https://www.python.org/downloads/. Tick "Add python.exe to PATH" if the installer shows it.
- **Git** from https://git-scm.com/downloads. The default choices in the installer are fine.

Then open a new PowerShell window.

**First time only:**

```powershell
cd ~
git clone https://Abinaya200923@github.com/Abinaya200923/ward-med-recorder.git
cd ward-med-recorder\backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
.venv\Scripts\python app.py --init
```

The repository is private, so Git opens a browser window: sign in as `Abinaya200923`. In Notepad, replace
the placeholder with your Sarvam API key and save.

**Every time:**

```powershell
cd ~\ward-med-recorder\backend
git pull
.venv\Scripts\python app.py
```

`git pull` gets the newest version. Open http://localhost:5000. Press Ctrl+C to stop the app.

## Get the code and run it on a Mac

You need Git and Python 3. If `git --version` or `python3 --version` in Terminal
offers to install the developer tools, accept, and wait for it to finish.

The repository is private, and GitHub does not accept your account password in
Terminal. Make a token once, signed in to GitHub as `Abinaya200923`:

1. Open https://github.com/settings/personal-access-tokens/new and type any name. Choose an expiry date after your project ends.
2. Under "Repository access", choose "Only select repositories", then `ward-med-recorder`.
3. Under "Permissions", add the repository permission "Contents" and leave it on "Read-only".
4. Generate the token and copy it. Keep it private, like a password.

**First time only:**

```sh
cd ~
git clone https://Abinaya200923@github.com/Abinaya200923/ward-med-recorder.git
```

When Terminal asks for a password, paste the token and press Enter. Nothing
shows while you paste. The Mac normally remembers it for next time.

If it says "Repository not found", the Mac may have sent another saved GitHub
login. This command ignores saved logins for this clone only:

```sh
GIT_ASKPASS= git clone -c credential.helper= -c credential.helper=osxkeychain https://Abinaya200923@github.com/Abinaya200923/ward-med-recorder.git
```

If that fails too, check that the token's repository access includes `ward-med-recorder`.

After cloning:

```sh
cd ~/ward-med-recorder/backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
open -e .env
.venv/bin/python app.py --init
```

In TextEdit, replace the placeholder with your Sarvam API key and save.

**Every time:**

```sh
cd ~/ward-med-recorder/backend
git pull
.venv/bin/python -m flask run --port 5001
```

Open http://localhost:5001. The Mac uses 5001 because AirPlay often uses port
5000, so read 5001 wherever this README says 5000. Press Ctrl+C to stop the app.
To let the bed box reach a Mac, add `--host 0.0.0.0` to the last command.

## Good to know about updates

- `git pull` never touches your key, beds, notes or recordings, because they are not on GitHub.
- If `requirements.txt` changed, run the `pip install` line again.
- Moving from an older copy? Stop the app, then copy `.env`, `ward.db` and the `recordings` folder from the old `backend` folder into the new one.

## Use the app

Open http://localhost:5000 for the nurse page, or http://localhost:5000/record
to record with the laptop microphone. Add, edit or delete beds at
http://localhost:5000/beds. A bed with recordings can't be deleted, and a bed's
name must match `BED_ID` in its bed box exactly.

The app picks up the doctor's and nurse's names if they are said in the
recording. The nurse can correct or add them before approving. If the bed has a
patient code, the nurse must also confirm that it matches the wristband.
The nurse can also play the recording while checking a draft, until it is approved.
An older `ward.db` is upgraded when the app starts, and its beds and notes are kept.

## Try it before the bed box is built

`pretend_box.py` uses the laptop's microphone and sends the sound to the app
just as the bed box will. Keep the app running, and open a second window.

On Windows:

```powershell
cd ~\ward-med-recorder\backend
.venv\Scripts\python -m pip install sounddevice
.venv\Scripts\python pretend_box.py
```

On a Mac:

```sh
cd ~/ward-med-recorder/backend
.venv/bin/python -m pip install sounddevice
.venv/bin/python pretend_box.py
```

The `pip install` line is needed only once. Press Enter to start and Enter to
stop. Add `--bed BED-08` for another bed, or `--wav file.wav` to send a WAV file
you already have. Each recording uses Sarvam credit.

## Set up the bed box (Arduino IDE)

Test one part at a time with the small sketches first. Each one says PASS or what to check.

| Sketch in `firmware/` | What it tests | Wiring needed |
|---|---|---|
| `step1_board` | Right board, right settings | USB cable only |
| `step2_lights_button` | LEDs and button | Both LEDs, button |
| `step3_mic` | Microphone | INMP441 |
| `step4_wifi` | Box can reach the app (sends no audio) | Nothing new |
| `bed_box` | The real bed box | Everything |

1. In `firmware/bed_box/`, copy `secrets.example.h` and name the copy `secrets.h`. Fill in your hotspot name and password, the laptop's IPv4 address (run `ipconfig`, or `ipconfig getifaddr en0` on a Mac), and the bed name. Use port 5001 on a Mac. `step4_wifi` needs a copy of the same `secrets.h` in its own folder.
2. Plug the USB cable into the board's port marked COM or UART.
3. In Tools, choose the board ESP32S3 Dev Module, PSRAM "OPI PSRAM", Flash Size "8MB" (it also works on a 16 MB board) and USB CDC On Boot "Disabled", then upload.
4. Keep the laptop and the box on the same hotspot. If Windows Firewall asks about Python, allow it on private networks, and set the hotspot to "Private network" in Windows Wi-Fi settings. Otherwise the box can't reach the laptop.

| Part | ESP32-S3 pin |
|---|---|
| INMP441 SCK / WS / SD | 4 / 5 / 6 |
| INMP441 VDD / GND and L/R | 3V3 / GND |
| Button (other leg to GND) | 7 |
| Red LED / green LED (220 ohm each) | 15 / 16 |

## What stays off GitHub

`.gitignore` keeps these on the laptop: `backend/.env` (API key),
every `secrets.h` in `firmware/` (Wi-Fi details), `ward.db` and `recordings/`.
If a key is ever committed by mistake, replace it with a new one in Sarvam's
dashboard. Deleting the file is not enough, because Git keeps old versions.

## Tests

From `backend`, run `.venv\Scripts\python test_app.py` on Windows or
`.venv/bin/python test_app.py` on a Mac. It uses a stand-in for
Sarvam, so it needs no key or internet and costs nothing. GitHub runs the same
test on Windows after each push to `backend/`, and compiles the firmware after
each push to `firmware/`. Results are in the Actions tab.
