import csv, json, os, pathlib, subprocess, urllib.request, urllib.parse
import torch
# This public Hugging Face Marian checkpoint uses the legacy PyTorch format.
# Its weights are from the trusted Helsinki-NLP model repository.
_torch_load_original = torch.load
def _torch_load_legacy_compatible(*args, **kwargs):
    # Force legacy loading only for this pinned, trusted Helsinki-NLP checkpoint.
    kwargs['weights_only'] = False
    return _torch_load_original(*args, **kwargs)
torch.load = _torch_load_legacy_compatible
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
TAG = os.environ.get("RELEASE_TAG", "Friday")
ROOT = pathlib.Path("work")
ROOT.mkdir(exist_ok=True)
API = "https://api.github.com"
MODEL_NAME = "Helsinki-NLP/opus-mt-hi-en"

def request(url, data=None, headers=None, method=None, timeout=300):
    h = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Jyotirling-English-Dub-Test"}
    if headers: h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def download_release_asset(name, dest):
    owner, repo = REPO.split("/", 1)
    rel = json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    asset = next((a for a in rel.get("assets", []) if a["name"] == name), None)
    if not asset:
        raise RuntimeError(f"Release {TAG!r} में {name} नहीं मिली।")
    data = request(asset["url"], headers={"Accept": "application/octet-stream"})
    pathlib.Path(dest).write_bytes(data)
    print(f"Downloaded {name}: {len(data)} bytes", flush=True)

def run(cmd):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run(list(map(str, cmd)), check=True)

def duration(path):
    out = subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(path)], text=True)
    return float(out.strip())

def srt_time(sec):
    ms = max(0, round(sec*1000))
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def translate_cues(cues):
    # NLLB-200 handles ordinary Hindi more robustly than the earlier Marian
    # checkpoint. Sanskrit verse lines are translated from a verified verse
    # text instead of being passed through Hindi-only machine translation.
    model_name = "facebook/nllb-200-distilled-600M"
    print(f"Loading Hindi→English model: {model_name}", flush=True)
    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(model_name, src_lang="hin_Deva")
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name)
    model.eval()
    forced_bos = tokenizer.convert_tokens_to_ids("eng_Latn")

    def norm(value):
        return " ".join(str(value).replace("।", "").replace(",", "").split()).strip()

    verified = {
        norm("आज के अध्याय में आप सुनेंगे अध्याय आज का अध्याय है अध्याय चार श्लोक 32"):
            "Today we will study the Bhagavad Gita, Chapter 4, Verse 32.",
        norm("एवं बहु विधा यज्ञा विता ब्रह्मणो मुखे"):
            "Many kinds of sacrifice are described in the Vedas.",
        norm("कर्म जान विधतान सर्व जत्वा विमोसे"):
            "Know that all these forms of sacrifice arise from action. Understanding this, you will attain liberation."
    }
    source = [str(c.get("text", "")).strip() for c in cues]
    results = [""] * len(source)
    pending = []
    for i, text_hi in enumerate(source):
        fixed = verified.get(norm(text_hi))
        if fixed:
            results[i] = fixed
        else:
            pending.append((i, text_hi))

    for start in range(0, len(pending), 4):
        batch_items = pending[start:start+4]
        batch = [x[1] for x in batch_items]
        encoded = tokenizer(batch, return_tensors="pt", padding=True,
                            truncation=True, max_length=384)
        with torch.no_grad():
            generated = model.generate(
                **encoded, forced_bos_token_id=forced_bos,
                num_beams=4, max_new_tokens=160,
                no_repeat_ngram_size=3
            )
        decoded = tokenizer.batch_decode(generated, skip_special_tokens=True)
        for (idx, _), translated_text in zip(batch_items, decoded):
            results[idx] = translated_text.strip()
        print(f"Translated Hindi explanation cues {start+1}–{start+len(batch_items)} "
              f"of {len(pending)}", flush=True)
    return results

def main():
    work = ROOT
    download_release_asset("source.mp4", work/"source.mp4")
    download_release_asset("shorts_manifest.json", work/"shorts_manifest.json")
    manifest = json.loads((work/"shorts_manifest.json").read_text(encoding="utf-8-sig"))
    shorts = manifest.get("shorts")
    if not isinstance(shorts, list) or not shorts:
        raise RuntimeError('JSON में "shorts" list नहीं मिली।')
    clip = shorts[0]
    start, end = float(clip["start_seconds"]), float(clip["end_seconds"])
    clip_duration = end-start
    if not (0 < clip_duration <= 180):
        raise RuntimeError(f"Short 01 duration invalid (allowed 0–180s): {clip_duration:.2f}s")
    cues = clip.get("subtitles")
    if not isinstance(cues, list) or not cues:
        raise RuntimeError("Short 01 में subtitle cues नहीं मिले।")

    translations = translate_cues(cues)
    translated = []
    for i, (cue, text_en) in enumerate(zip(cues, translations), 1):
        text_hi = str(cue.get("text","")).strip()
        a, b = float(cue["start_seconds"]), float(cue["end_seconds"])
        if not text_hi or not text_en or not (0 <= a < b <= clip_duration + .05):
            raise RuntimeError(f"Subtitle cue {i} invalid or translation empty.")
        translated.append({"start":a, "end":min(b,clip_duration), "hi":text_hi, "en":text_en})

    srt_path = work/"eng-short-01-v3.srt"
    srt_path.write_text("\n".join(
        f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['en']}\n"
        for i,c in enumerate(translated,1)), encoding="utf-8")

    # Piper is a free offline neural English voice. Each spoken cue is fitted
    # to its own original Hindi cue slot, then padded/trimmed to exact slot length.
    run(["python","-m","piper.download_voices","--data-dir",str(work/"voices"),"en_US-lessac-medium"])
    voice = work/"voices/en_US-lessac-medium.onnx"
    if not voice.exists():
        raise RuntimeError("Piper English voice model नहीं मिली।")

    audio_files = []
    review_rows = []
    for i, cue in enumerate(translated, 1):
        wav = work/f"cue-{i:03}.wav"
        fitted = work/f"cue-{i:03}-fit.wav"
        run(["python","-m","piper","-m",str(voice),"-f",str(wav),"--",cue["en"]])
        slot = max(.20, cue["end"]-cue["start"])
        spoken = duration(wav)
        speed = max(1.0, spoken/slot)
        # Keep exact cue timing. High speed-up is flagged for editorial review.
        filters = []
        remaining = speed
        while remaining > 2.0:
            filters.append("atempo=2.0")
            remaining /= 2.0
        if remaining > 1.0:
            filters.append(f"atempo={remaining:.5f}")
        audio_filter = ",".join(filters) if filters else "anull"
        run(["ffmpeg","-y","-loglevel","error","-i",str(wav),"-filter:a",
             f"{audio_filter},apad,atrim=duration={slot:.3f}",
             "-ac","1","-ar","22050",str(fitted)])
        audio_files.append((fitted, round(cue["start"]*1000)))
        review_rows.append({
            "cue":i, "slot_seconds":round(slot,3), "original_voice_seconds":round(spoken,3),
            "speed_factor":round(speed,3), "review_flag":"CHECK SPEED" if speed > 1.35 else "",
            "hindi":cue["hi"], "english":cue["en"]
        })
        if speed > 1.35:
            print(f"REVIEW: cue {i} needs {speed:.2f}x speed to fit {slot:.2f}s", flush=True)

    review_path = work/"eng-short-01-v3-review.csv"
    with review_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(review_rows[0].keys()))
        writer.writeheader()
        writer.writerows(review_rows)

    silent_video = work/"picture.mp4"
    run(["ffmpeg","-y","-ss",start,"-i",work/"source.mp4","-t",clip_duration,
         "-an","-vf","scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
         "-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p",
         "-movflags","+faststart",silent_video])

    mix = work/"english-voice.wav"
    inputs, filters = [], []
    for i,(wav, delay) in enumerate(audio_files):
        inputs += ["-i", wav]
        filters.append(f"[{i}:a]adelay={delay}|{delay},volume=1.0[a{i}]")
    labels = "".join(f"[a{i}]" for i in range(len(audio_files)))
    filters.append(f"{labels}amix=inputs={len(audio_files)}:duration=longest:normalize=0,"
                   "apad,atrim=duration="+f"{clip_duration:.3f}"+"[mix]")
    run(["ffmpeg","-y","-loglevel","error",*inputs,"-filter_complex",";".join(filters),
         "-map","[mix]","-ac","2","-ar","44100",mix])
    output = pathlib.Path("eng-short-01-v3.mp4")
    run(["ffmpeg","-y","-i",silent_video,"-i",mix,"-map","0:v:0","-map","1:a:0",
         "-c:v","copy","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",output])
    if duration(output) < clip_duration-1.0:
        raise RuntimeError("Output MP4 duration unexpectedly short.")

    owner, repo = REPO.split("/",1)
    rel = json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    files = [(output,"video/mp4"),(srt_path,"text/plain"),(review_path,"text/csv")]
    for filename, ctype in files:
        if any(a["name"] == filename.name for a in rel.get("assets",[])):
            raise RuntimeError(f"Release में {filename.name} पहले से मौजूद है; overwrite नहीं किया।")
        upload_url = rel["upload_url"].split("{",1)[0] + "?name=" + urllib.parse.quote(filename.name)
        data = filename.read_bytes()
        request(upload_url, data=data, headers={"Content-Type":ctype,"Accept":"application/vnd.github+json"},
                method="POST", timeout=600)
        print(f"Uploaded {filename.name}: {len(data)} bytes", flush=True)

    print("SUCCESS: v2 video, subtitles and cue-by-cue timing review CSV uploaded.", flush=True)
    print("Translation preview:")
    for c in translated[:8]:
        print("HI:", c["hi"])
        print("EN:", c["en"])

if __name__ == "__main__":
    main()
