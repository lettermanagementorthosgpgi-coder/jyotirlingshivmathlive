import json, os, re, subprocess, urllib.request, urllib.parse, pathlib, sys, hashlib
from argostranslate import package, translate

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
TAG = os.environ.get("RELEASE_TAG", "Friday")
ROOT = pathlib.Path("work")
ROOT.mkdir(exist_ok=True)
API = "https://api.github.com"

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
    return rel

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

    # Install the published offline Hindi-to-English Argos model.
    model_file = work/"translate-hi_en-1_1.argosmodel"
    model_url = "https://huggingface.co/TiberiuCristianLeon/Argostranslate/resolve/52632ee42da594912409d9a2ccc601984385de4d/translate-hi_en-1_1.argosmodel"
    print(f"Downloading Argos Hindi→English model from pinned Hugging Face mirror: {model_url}", flush=True)
    req = urllib.request.Request(model_url, headers={"User-Agent":"Jyotirling-English-Dub-Test"})
    with urllib.request.urlopen(req, timeout=600) as response, open(model_file, "wb") as target:
        while True:
            chunk = response.read(1024*1024)
            if not chunk: break
            target.write(chunk)
    expected_sha256 = "f99eadf297073c0f5a320df5d634ebb73e9ab0b819404edf7bd0a0daf6b1ce43"
    actual_sha256 = hashlib.sha256(model_file.read_bytes()).hexdigest()
    if model_file.stat().st_size < 1_000_000 or actual_sha256 != expected_sha256:
        raise RuntimeError(f"Argos model download invalid: size={model_file.stat().st_size}, sha256={actual_sha256}")
    package.install_from_path(str(model_file))
    langs = translate.get_installed_languages()
    hi = next((x for x in langs if x.code == "hi"), None)
    en = next((x for x in langs if x.code == "en"), None)
    if not hi or not en:
        raise RuntimeError("Argos Hindi/English language model install नहीं हुआ।")
    translator = hi.get_translation(en)

    # Stanza's Hindi tokenizer checkpoint is a trusted legacy model shipped by
    # the Argos/Stanza model pipeline. New PyTorch defaults to weights_only=True,
    # which rejects this legacy checkpoint format. Allow the trusted checkpoint.
    import torch
    _original_torch_load = torch.load
    def _trusted_legacy_torch_load(*args, **kwargs):
        kwargs["weights_only"] = False
        return _original_torch_load(*args, **kwargs)
    torch.load = _trusted_legacy_torch_load

    # Piper's free offline US-English neural voice.
    run(["python","-m","piper.download_voices","--data-dir",str(work/"voices"),"en_US-lessac-medium"])
    voice = work/"voices/en_US-lessac-medium.onnx"
    if not voice.exists():
        raise RuntimeError("Piper English voice model नहीं मिली।")

    translated = []
    for i, cue in enumerate(cues, 1):
        text_hi = str(cue.get("text","")).strip()
        a, b = float(cue["start_seconds"]), float(cue["end_seconds"])
        if not text_hi or not (0 <= a < b <= clip_duration + .05):
            raise RuntimeError(f"Subtitle cue {i} invalid.")
        text_en = translator.translate(text_hi).strip()
        if not text_en:
            raise RuntimeError(f"Subtitle cue {i} का English translation खाली है।")
        translated.append({"start":a, "end":min(b,clip_duration), "hi":text_hi, "en":text_en})

    (work/"eng-short-01.srt").write_text("\n".join(
        f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['en']}\n"
        for i,c in enumerate(translated,1)), encoding="utf-8")

    audio_files = []
    for i, cue in enumerate(translated, 1):
        txt = work/f"cue-{i:03}.txt"
        wav = work/f"cue-{i:03}.wav"
        txt.write_text(cue["en"], encoding="utf-8")
        run(["python","-m","piper","-m",str(voice),"-f",str(wav),"--",cue["en"]])
        slot = max(.25, cue["end"]-cue["start"])
        spoken = duration(wav)
        if spoken > slot:
            factor = min(2.5, spoken/slot)
            adjusted = work/f"cue-{i:03}-fit.wav"
            run(["ffmpeg","-y","-loglevel","error","-i",str(wav),"-filter:a",f"atempo={factor:.5f}",
                 "-ac","1","-ar","22050",str(adjusted)])
            wav = adjusted
        audio_files.append((wav, round(cue["start"]*1000)))

    # Trim the original picture at the exact JSON boundaries and replace its sound.
    silent_video = work/"picture.mp4"
    run(["ffmpeg","-y","-ss",start,"-i",work/"source.mp4","-t",clip_duration,
         "-an","-vf","scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
         "-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p",
         "-movflags","+faststart",silent_video])

    mix = work/"english-voice.wav"
    inputs = []
    filters = []
    for i,(wav, delay) in enumerate(audio_files):
        inputs += ["-i", wav]
        filters.append(f"[{i}:a]adelay={delay}|{delay},volume=1.0[a{i}]")
    labels = "".join(f"[a{i}]" for i in range(len(audio_files)))
    filters.append(f"{labels}amix=inputs={len(audio_files)}:duration=longest:normalize=0,"
                   "apad,atrim=duration="+f"{clip_duration:.3f}"+"[mix]")
    run(["ffmpeg","-y","-loglevel","error",*inputs,"-filter_complex",";".join(filters),
         "-map","[mix]","-ac","2","-ar","44100",mix])
    output = pathlib.Path("eng-short-01.mp4")
    run(["ffmpeg","-y","-i",silent_video,"-i",mix,"-map","0:v:0","-map","1:a:0",
         "-c:v","copy","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",output])
    if duration(output) < clip_duration-1.0:
        raise RuntimeError("Output MP4 duration unexpectedly short.")

    # Upload only the new English test assets; do not overwrite an existing Release asset.
    owner, repo = REPO.split("/",1)
    rel = json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    for filename, ctype in [(output,"video/mp4"),(work/"eng-short-01.srt","text/plain")]:
        if any(a["name"] == filename.name for a in rel.get("assets",[])):
            raise RuntimeError(f"Release में {filename.name} पहले से मौजूद है; सुरक्षित रहने के लिए overwrite नहीं किया।")
        upload_url = rel["upload_url"].split("{",1)[0] + "?name=" + urllib.parse.quote(filename.name)
        data = filename.read_bytes()
        request(upload_url, data=data, headers={"Content-Type":ctype,"Accept":"application/vnd.github+json"},
                method="POST", timeout=600)
        print(f"Uploaded {filename.name}: {len(data)} bytes", flush=True)

    print("SUCCESS: eng-short-01.mp4 and eng-short-01.srt are in the selected Release.", flush=True)
    print("Translated cue preview:")
    for c in translated[:5]:
        print("HI:", c["hi"])
        print("EN:", c["en"])

if __name__ == "__main__":
    main()
