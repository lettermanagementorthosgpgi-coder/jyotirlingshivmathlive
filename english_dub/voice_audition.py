import pathlib, subprocess

OUT = pathlib.Path("voice-test-output")
OUT.mkdir(exist_ok=True)
TEXT = (
    "The Bhagavad Gita teaches us that true knowledge is greater than material offerings. "
    "When we understand the wisdom behind our actions, our actions themselves become a path "
    "to spiritual growth. Let us reflect on this teaching with clarity, patience, and devotion."
)
VOICES = ["en_US-ryan-medium", "en_US-john-medium", "en_US-lessac-medium"]

for voice in VOICES:
    subprocess.run([
        "python", "-m", "piper.download_voices",
        "--data-dir", str(OUT / "voices"), voice
    ], check=True)
    model = OUT / "voices" / f"{voice}.onnx"
    wav = OUT / f"{voice}.wav"
    subprocess.run([
        "python", "-m", "piper", "-m", str(model),
        "-f", str(wav), "--", TEXT
    ], check=True)
    print(f"Created {wav}", flush=True)

(OUT / "LISTENING-GUIDE.txt").write_text(
    "All three files speak exactly the same English paragraph.\n"
    "1. en_US-ryan-medium.wav — compare depth and authority\n"
    "2. en_US-john-medium.wav — compare maturity and clarity\n"
    "3. en_US-lessac-medium.wav — current reference voice\n"
    "This is only a voice audition. It does not change or publish any video.\n",
    encoding="utf-8"
)
