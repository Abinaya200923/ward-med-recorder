# pretend_box.py: acts like the bed box, using the laptop's microphone, until the real box is built.
# It sends the same kind of audio, to the same /upload address, as firmware/bed_box does.
# Start the app first. Then, in a second window:
#   python pretend_box.py                  record with the laptop microphone
#   python pretend_box.py --wav test.wav   send a WAV file you already have
# Role-play recordings only. Each one uses Sarvam credit.
import argparse, io, sys, wave
import requests

SAMPLE_RATE = 16000                              # these three match bed_box.ino
MAX_SECONDS = 90
BYTES_PER_SECOND = SAMPLE_RATE * 2               # 16-bit samples = 2 bytes each


def make_wav(samples):
    """Put the 44-byte WAV header in front of the samples, as the box does."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
        w.writeframes(samples)
    return buf.getvalue()


def record():
    """Press Enter to start, press Enter to stop. Returns the samples."""
    try:
        import sounddevice
    except ImportError:
        sys.exit("First install the microphone package, with the same python you used here:\n"
                 f"  {sys.executable} -m pip install sounddevice")
    samples = bytearray()

    def on_sound(data, frames, time, status):    # called many times a second with new samples
        samples.extend(bytes(data))
        if len(samples) >= MAX_SECONDS * BYTES_PER_SECOND:
            print(f"\n{MAX_SECONDS} seconds is the limit. Press Enter to send.")
            raise sounddevice.CallbackStop

    input("Press Enter to start recording. ")
    try:
        with sounddevice.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", callback=on_sound):
            input("RED LIGHT ON: recording. Press Enter to stop. ")
    except sounddevice.PortAudioError as e:
        sys.exit(f"Could not use the microphone: {e}")
    samples = bytes(samples[:MAX_SECONDS * BYTES_PER_SECOND])
    print(f"Red light off. Recorded {len(samples) / BYTES_PER_SECOND:.1f} seconds.")
    if not any(samples):
        sys.exit("The recording is completely silent, so it was not sent. Allow microphone access for this "
                 "window's app in the computer's privacy settings, then try again.")
    return samples


def send(wav, server, bed):
    """The same request the box makes. Returns True if the app took the recording."""
    try:
        r = requests.post(f"{server}/upload", data=wav, timeout=30,
                          headers={"Content-Type": "audio/wav", "X-Bed-Id": bed})
    except requests.RequestException:
        print(f"RED BLINKS: no answer from {server}. Is the app running?")
        return False
    if r.status_code == 200:
        print(f"GREEN BLINKS: sent. Open {server}/bed/{bed} to see the draft note.")
        return True
    print(f"RED BLINKS: the app said HTTP {r.status_code}: {r.text.strip()[:200]}")
    return False


if __name__ == "__main__":
    port = 5001 if sys.platform == "darwin" else 5000        # the README uses 5001 on a Mac
    p = argparse.ArgumentParser(description="Pretend to be the bed box.")
    p.add_argument("--bed", default="BED-07", help="bed name, as on the Manage beds page")
    p.add_argument("--server", default=f"http://localhost:{port}", help="address of the app")
    p.add_argument("--wav", help="send this WAV file instead of recording")
    args = p.parse_args()

    if args.wav:
        try:
            with wave.open(args.wav, "rb") as w:             # also checks that it really is a WAV file
                if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SAMPLE_RATE):
                    print("Note: the real box sends 16 kHz, 16-bit, mono. This file is different.")
        except (OSError, EOFError, wave.Error):
            sys.exit(f"Can't use {args.wav}. Check the file name. It must be a WAV file, not MP3 or M4A.")
        with open(args.wav, "rb") as f:
            wav = f.read()
    else:
        wav = make_wav(record())
    sys.exit(0 if send(wav, args.server.rstrip("/"), args.bed) else 1)
