import base64
import json
import os
import uuid
import re
import subprocess
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

INPUT = Path("shorts_input")
VIDEO = INPUT / "source.mp4"
TRANSCRIPT_DIR = INPUT
OUTPUT = Path("shorts_output")


def run(command, timeout=1800):
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-4000:])


def seconds(value):
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    if len(parts) == 2:
        hours = 0
        minutes, sec = parts
    elif len(parts) == 3:
        hours, minutes, sec = parts
    else:
        raise ValueError("Invalid timestamp")
    return int(hours) * 3600 + int(minutes) * 60 + float(sec)


def parse_transcript(path):
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r", "")
    cues = []
    # SRT and WebVTT
    blocks = re.split(r"\n\s*\n", raw.strip())
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((line for line in lines if "-->" in line), None)
        if timing:
            left, right = timing.split("-->", 1)
            right = right.strip().split()[0]
            try:
                start, end = seconds(left.strip().split()[0]), seconds(right)
            except Exception:
                continue
            index = lines.index(timing)
            text = re.sub(r"<[^>]*>", "", " ".join(lines[index + 1:])).strip()
            if text and end > start:
                cues.append({"start": start, "end": end, "text": text})
            continue
        # YouTube .sbv format: start,end on one line
        if lines and "," in lines[0] and len(lines[0].split(",")) == 2:
            try:
                start, end = [seconds(x) for x in lines[0].split(",")]
            except Exception:
                continue
            text = " ".join(lines[1:]).strip()
            if text and end > start:
                cues.append({"start": start, "end": end, "text": text})
    cues.sort(key=lambda x: x["start"])
    return cues


def ask_ai(prompt):
    # Existing configured providers and fallback order are preserved.
    cloudflare_token = os.getenv("CLOUDFLARE_API_TOKEN")
    cloudflare_account = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    if cloudflare_token and cloudflare_account:
        try:
            model = os.getenv("CLOUDFLARE_TEXT_MODEL", "@cf/openai/gpt-oss-120b")
            url = f"https://api.cloudflare.com/client/v4/accounts/{cloudflare_account}/ai/run/{model}"
            payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 5000}
            request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode(),
                              headers={"Authorization": f"Bearer {cloudflare_token}",
                                       "Content-Type": "application/json"})
            with urlopen(request, timeout=240) as response:
                data = json.loads(response.read())
            result = data.get("result", data)
            answer = None
            if isinstance(result, dict):
                for key in ("response", "text", "output_text", "content"):
                    value = result.get(key)
                    if isinstance(value, str) and value.strip():
                        answer = value.strip()
                        break
                if not answer:
                    choices = result.get("choices") or data.get("choices") or []
                    if choices:
                        message = choices[0].get("message", {})
                        value = message.get("content") or choices[0].get("text")
                        if isinstance(value, str) and value.strip():
                            answer = value.strip()
            if answer:
                return answer, "Cloudflare"
            detail = json.dumps(data, ensure_ascii=False)[:900]
            raise RuntimeError("Cloudflare response में text नहीं मिला: " + detail)
        except Exception as exc:
            print("Cloudflare unavailable; trying OpenAI:", exc)

    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            payload = {"model": os.getenv("OPENAI_TEXT_MODEL", "gpt-4o-mini"),
                       "messages": [{"role": "user", "content": prompt}],
                       "response_format": {"type": "json_object"}}
            request = Request("https://api.openai.com/v1/chat/completions",
                              data=json.dumps(payload, ensure_ascii=False).encode(),
                              headers={"Authorization": f"Bearer {openai_key}",
                                       "Content-Type": "application/json"})
            with urlopen(request, timeout=240) as response:
                data = json.loads(response.read())
            return data["choices"][0]["message"]["content"], "OpenAI"
        except Exception as exc:
            print("OpenAI unavailable; trying Gemini:", exc)

    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        model = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.8-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        payload = {"contents": [{"parts": [{"text": prompt}]}],
                   "generationConfig": {"responseMimeType": "application/json",
                                        "maxOutputTokens": 5000}}
        request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=240) as response:
            data = json.loads(response.read())
        return data["candidates"][0]["content"]["parts"][0]["text"], "Gemini"

    raise RuntimeError("Cloudflare, OpenAI या Gemini में से कोई AI configuration उपलब्ध नहीं है।")



def transcribe_with_openai(video_path, work_dir):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY unavailable")
    chunk_dir = work_dir / "whisper_chunks"
    chunk_dir.mkdir(exist_ok=True)
    run(["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000",
         "-b:a", "48k", "-f", "segment", "-segment_time", "300",
         "-reset_timestamps", "1", str(chunk_dir / "speech_%04d.mp3")])
    cues = []
    for audio in sorted(chunk_dir.glob("speech_*.mp3")):
        offset = int(audio.stem.split("_")[-1]) * 300
        boundary = "----ChatGPT" + uuid.uuid4().hex
        fields = [("model", "whisper-1"), ("response_format", "verbose_json"),
                  ("timestamp_granularities[]", "segment"), ("language", "hi"),
                  ("prompt", "Hindi spiritual discourse. Carefully transcribe Sanskrit names and religious terms.")]
        body = bytearray()
        for name, value in fields:
            body.extend((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n").encode())
        body.extend((f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n").encode())
        body.extend(audio.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        req = Request("https://api.openai.com/v1/audio/transcriptions", data=bytes(body),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urlopen(req, timeout=900) as response:
            data = json.loads(response.read())
        for seg in data.get("segments", []):
            text = str(seg.get("text", "")).strip()
            start, end = offset + float(seg.get("start", 0)), offset + float(seg.get("end", 0))
            if text and end > start:
                cues.append({"start": start, "end": end, "text": text})
    if not cues:
        raise RuntimeError("Whisper returned no timestamped Hindi segments")
    return cues

def transcribe_with_gemini(video_path, work_dir):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY unavailable")
    chunk_dir = work_dir / "audio_chunks"
    chunk_dir.mkdir(exist_ok=True)
    run(["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000",
         "-b:a", "48k", "-f", "segment", "-segment_time", "45",
         "-reset_timestamps", "1", str(chunk_dir / "chunk_%04d.mp3")])
    model = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.8-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    cues = []
    for chunk in sorted(chunk_dir.glob("chunk_*.mp3")):
        offset = int(chunk.stem.split("_")[-1]) * 45
        prompt = ("Transcribe the spoken Hindi exactly, do not summarize or rewrite. Return JSON only: "
                  "{\"segments\":[{\"start\":0.0,\"end\":3.0,\"text\":\"...\"}]}. "
                  "Times must be relative to the start of this 45-second audio chunk.")
        payload = {"contents": [{"parts": [
            {"text": prompt},
            {"inline_data": {"mime_type": "audio/mpeg", "data": base64.b64encode(chunk.read_bytes()).decode("ascii")}}
        ]}], "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 5000}}
        req = Request(url, data=json.dumps(payload, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=300) as response:
            data = json.loads(response.read())
        answer = data["candidates"][0]["content"]["parts"][0]["text"]
        for seg in parse_ai_json(answer).get("segments", []):
            text = str(seg.get("text", "")).strip()
            start = offset + max(0.0, float(seg.get("start", 0)))
            end = offset + min(45.0, float(seg.get("end", 0)))
            if text and end > start:
                cues.append({"start": start, "end": end, "text": text})
    if not cues:
        raise RuntimeError("Gemini returned no timestamped audio transcript")
    return cues


def transcribe_video(video_path, work_dir):
    try:
        cues = transcribe_with_openai(video_path, work_dir)
        print(f"Audio transcription successful: OpenAI Whisper ({len(cues)} segments)")
        return cues, "OpenAI Whisper"
    except Exception as exc:
        print("OpenAI Whisper unavailable; trying Gemini audio:", exc)
    cues = transcribe_with_gemini(video_path, work_dir)
    print(f"Audio transcription successful: Gemini ({len(cues)} segments)")
    return cues, "Gemini Audio"


def validate_video(path):
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                             "-of", "json", str(path)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"MP4 validation failed: {path.name}")
    kinds = {stream.get("codec_type") for stream in json.loads(result.stdout).get("streams", [])}
    if "video" not in kinds or "audio" not in kinds:
        raise RuntimeError(f"{path.name} has no valid video/audio stream; refusing to package it.")


def parse_ai_json(answer):
    answer = answer.strip()
    answer = re.sub(r"^\`\`\`(?:json)?\s*|\s*\`\`\`$", "", answer, flags=re.I)
    return json.loads(answer)


def format_srt_time(value):
    ms = max(0, int(round(value * 1000)))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def main():
    if not VIDEO.is_file():
        raise RuntimeError("shorts_input/source.mp4 नहीं मिली। मूल MP4 इसी नाम से upload करें।")
    transcript_files = [p for p in TRANSCRIPT_DIR.iterdir()
                        if p.is_file() and p.suffix.lower() in (".srt", ".vtt", ".sbv")]
    if len(transcript_files) != 1:
        raise RuntimeError("shorts_input में केवल एक timestamped .srt, .vtt या .sbv Transcript रखें।")
    transcript_path = transcript_files[0]
    work_dir = INPUT / "transcription_work"
    work_dir.mkdir(exist_ok=True)
    cues, transcription_provider = transcribe_video(VIDEO, work_dir)
    cues.sort(key=lambda item: item["start"])
    cues = [{"start": float(c["start"]), "end": float(c["end"]),
             "text": re.sub(r"\\s+", " ", str(c["text"])).strip()}
            for c in cues if str(c.get("text", "")).strip() and float(c["end"]) > float(c["start"])]
    if not cues:
        raise RuntimeError("No usable Hindi transcript could be generated from the original audio.")

    count = int(os.getenv("SHORTS_COUNT", "5"))
    minimum = int(os.getenv("SHORTS_MIN_SECONDS", "10"))
    maximum = int(os.getenv("SHORTS_MAX_SECONDS", "60"))
    if not 1 <= count <= 10 or not 5 <= minimum < maximum <= 60:
        raise RuntimeError("Shorts संख्या 1–10 और अवधि 5–60 सेकंड के बीच रखें।")

    prompt = (
        "आप हिंदी आध्यात्मिक/धार्मिक व्याख्यान के Shorts editor हैं। नीचे दिए timestamped transcript से "
        f"{count} अलग-अलग सबसे प्रभावशाली Shorts चुनें। हर Short {minimum} से {maximum} सेकंड का हो। "
        "क्लिप का आरंभ और अंत उपलब्ध transcript cue के समय से लें; किसी वाक्य/विचार को बीच में न काटें। "
        "एक ही अंश दोहराएँ नहीं। मूल transcript के शब्द न बदलें और कोई कथन न गढ़ें। "
        "वीडियो की कटिंग इन्हीं timestamps पर होगी; subtitles मूल transcript से लिए जाएँगे। "
        "केवल वैध JSON लौटाएँ, Markdown नहीं। Schema: "
        '{"clips":[{"start":12.0,"end":48.0,"title":"संक्षिप्त आकर्षक हिंदी शीर्षक",'
        '"description":"संक्षिप्त हिंदी विवरण और उपयुक्त hashtags"}]} '
        "start/end seconds में पूरे वीडियो के absolute timestamps हैं। "
        "Transcript: " + json.dumps(cues, ensure_ascii=False)
    )
    answer, provider = ask_ai(prompt)
    clips = parse_ai_json(answer).get("clips", [])
    duration = cues[-1]["end"]
    selected = []
    for clip in clips:
        try:
            start, end = float(clip["start"]), float(clip["end"])
            if not (0 <= start < end <= duration + 1):
                continue
            if not minimum <= end - start <= maximum:
                continue
            if not any(start < c["end"] and end > c["start"] for c in selected):
                selected.append({"start": start, "end": end,
                                 "title": str(clip.get("title", "")).strip(),
                                 "description": str(clip.get("description", "")).strip()})
        except (KeyError, TypeError, ValueError):
            continue
        if len(selected) == count:
            break
    if not selected:
        raise RuntimeError("AI ने निर्धारित अवधि में कोई उपयुक्त पूरा विचार वाला Short नहीं चुना।")

    OUTPUT.mkdir(exist_ok=True)
    manifest = {"source_video": VIDEO.name, "transcript": transcript_path.name,
                "transcription_source": transcription_provider, "clip_selection_ai": provider, "shorts": []}
    for index, clip in enumerate(selected, 1):
        start, end = clip["start"], clip["end"]
        srt_path = OUTPUT / f"short_{index:02d}.srt"
        subtitle_lines = []
        cue_number = 0
        for cue in cues:
            left = max(start, cue["start"])
            right = min(end, cue["end"])
            if right <= left:
                continue
            cue_number += 1
            subtitle_lines.extend([
                str(cue_number),
                f"{format_srt_time(left - start)} --> {format_srt_time(right - start)}",
                cue["text"], ""
            ])
        if not cue_number:
            raise RuntimeError(f"Short {index} के समय में कोई subtitle cue नहीं मिला।")
        srt_path.write_text("\n".join(subtitle_lines), encoding="utf-8")

        mp4_path = OUTPUT / f"short_{index:02d}.mp4"
        subtitle_filter = (
            f"subtitles=filename='{srt_path.as_posix()}':"
            "force_style='FontName=Noto Sans Devanagari,Bold=1,FontSize=22,"
            "Outline=3,Shadow=1,Alignment=2,MarginV=190'"
        )
        video_filter = (
            "split=2[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=28:12[blur];"
            "[fg]scale=1080:608:force_original_aspect_ratio=decrease[main];"
            "[blur][main]overlay=(W-w)/2:(H-h)/2,"
            + subtitle_filter
        )
        run(["ffmpeg", "-y", "-ss", str(start), "-i", str(VIDEO),
             "-t", str(end - start), "-vf", video_filter,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
             "-c:a", "aac", "-movflags", "+faststart", str(mp4_path)])
        validate_video(mp4_path)
        manifest["shorts"].append({
            "file": mp4_path.name, "subtitle_file": srt_path.name,
            "start_seconds": start, "end_seconds": end,
            "title": clip["title"], "description": clip["description"]
        })

    if len(manifest["shorts"]) != len(selected):
        raise RuntimeError("Not all Shorts passed MP4 validation; ZIP creation aborted.")
    (OUTPUT / "metadata.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with zipfile.ZipFile("youtube_shorts_package.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(OUTPUT.iterdir()):
            if file.is_file():
                archive.write(file, file.name)
    print(f"{len(selected)} Shorts तैयार। ZIP: youtube_shorts_package.zip")


if __name__ == "__main__":
    main()
