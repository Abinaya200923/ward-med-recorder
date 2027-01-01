# sarvam_hello.py: one test call to Sarvam AI. Run:  python sarvam_hello.py
import os, sys
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), encoding="utf-8-sig")
key = os.environ.get("SARVAM_API_KEY")
if not key:
    sys.exit("No key found. Paste it after SARVAM_API_KEY= in backend/.env")

client = SarvamAI(api_subscription_key=key)
response = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[{"role": "user", "content": "Say hello in Tamil and in English, in one short line."}],
)
print(response.choices[0].message.content)
