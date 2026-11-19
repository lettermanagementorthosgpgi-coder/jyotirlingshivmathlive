import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

INPUT = Path("shorts_input")
VIDEO = INPUT / "source.mp4"
MANIFEST_PATH = INPUT / "shorts_manifest.json"
OUTPUT = Path("shorts_output")


def run(command, timeout=1800):
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-4000:])


def get_video_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(
            f"Could not read source video duration: {(result.stderr or result.stdout)[-1500:]}"
        )
    try:
        duration = float(result.stdout.strip())
    except (TypeError, ValueError):
        raise RuntimeError("Source video duration is missing or invalid.")
    if duration <= 0:
        raise RuntimeError("Source video has zero or invalid duration.")
    return duration


def validate_video(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
         "-of", "json", str(path)],
        capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(f"MP4 validation failed: {path.name}")
    kinds = {
        stream.get("codec_type")
        for stream in json.loads(result.stdout).get("streams", [])
    }
    if "video" not in kinds or "audio" not in kinds:
        raise RuntimeError(
            f"{path.name} has no valid video/audio stream; refusing to package it."
        )


def format_srt_time(value):
    ms = max(0, int(round(value * 1000)))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def load_and_validate_manifest(source_duration, count, minimum, maximum):
    if not MANIFEST_PATH.is_file():
        raise RuntimeError(
            "shorts_input/shorts_manifest.json नहीं मिली। Release में यह JSON file upload करें।"
        )
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"shorts_manifest.json valid UTF-8 JSON नहीं है: {exc}")

    clips = data.get("shorts") if isinstance(data, dict) else None
    if not isinstance(clips, list):
        raise RuntimeError('Manifest में "shorts" नाम की JSON list होनी चाहिए।')
    if len(clips) != count:
        raise RuntimeError(
            f"Manifest में {len(clips)} Shorts हैं, जबकि workflow में {count} माँगे गए हैं।"
        )

    validated = []
    for index, item in enumerate(clips, 1):
        if not isinstance(item, dict):
            raise RuntimeError(f"Short {index}: entry JSON object होना चाहिए।")
        try:
            start = float(item["start_seconds"])
            end = float(item["end_seconds"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError(
                f"Short {index}: start_seconds और end_seconds numeric होने चाहिए।"
            )

        if not (0 <= start < end <= source_duration):
            raise RuntimeError(
                f"Short {index}: timestamps source video की सीमा से बाहर हैं "
                f"(0–{source_duration:.3f} seconds)।"
            )
        if not (minimum <= end - start <= maximum):
            raise RuntimeError(
                f"Short {index}: duration {end - start:.2f}s है; "
                f"अनुमत सीमा {minimum}–{maximum}s है।"
            )

        title = str(item.get("title", "")).strip()
        description = str(item.get("description", "")).strip()
        subtitles = item.get("subtitles")
        if not title:
            raise RuntimeError(f"Short {index}: title खाली नहीं हो सकता।")
        if not description:
            raise RuntimeError(f"Short {index}: description खाली नहीं हो सकता।")
        if not isinstance(subtitles, list) or not subtitles:
            raise RuntimeError(
                f"Short {index}: subtitles list खाली है या मौजूद नहीं है।"
            )

        clip_duration = end - start
        clean_subtitles = []
        for cue_number, cue in enumerate(subtitles, 1):
            if not isinstance(cue, dict):
                raise RuntimeError(f"Short {index}, subtitle {cue_number}: invalid entry.")
            try:
                sub_start = float(cue["start_seconds"])
                sub_end = float(cue["end_seconds"])
            except (KeyError, TypeError, ValueError):
                raise RuntimeError(
                    f"Short {index}, subtitle {cue_number}: timestamps numeric होने चाहिए।"
                )
            text = re.sub(r"\s+", " ", str(cue.get("text", ""))).strip()
            if not text:
                raise RuntimeError(
                    f"Short {index}, subtitle {cue_number}: text खाली नहीं हो सकता।"
                )
            if not (0 <= sub_start < sub_end <= clip_duration + 0.05):
                raise RuntimeError(
                    f"Short {index}, subtitle {cue_number}: subtitle timestamps "
                    "clip की अवधि के भीतर होने चाहिए।"
                )
            clean_subtitles.append({
                "start_seconds": sub_start,
                "end_seconds": min(sub_end, clip_duration),
                "text": text
            })

        clean_subtitles.sort(key=lambda cue: cue["start_seconds"])
        for previous, current in zip(clean_subtitles, clean_subtitles[1:]):
            if current["start_seconds"] < previous["end_seconds"] - 0.02:
                raise RuntimeError(
                    f"Short {index}: subtitle cues overlap कर रहे हैं; manifest ठीक करें।"
                )

        validated.append({
            "start_seconds": start,
            "end_seconds": end,
            "title": title,
            "description": description,
            "subtitles": clean_subtitles
        })

    ordered = sorted(validated, key=lambda clip: clip["start_seconds"])
    for previous, current in zip(ordered, ordered[1:]):
        if current["start_seconds"] < previous["end_seconds"]:
            raise RuntimeError("Manifest में दो Shorts के video timestamps आपस में overlap हैं।")

    return validated


def write_srt(path, subtitles):
    lines = []
    for number, cue in enumerate(subtitles, 1):
        lines.extend([
            str(number),
            f"{format_srt_time(cue['start_seconds'])} --> "
            f"{format_srt_time(cue['end_seconds'])}",
            cue["text"],
            ""
        ])
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    if not VIDEO.is_file():
        raise RuntimeError("shorts_input/source.mp4 नहीं मिली। Release में source.mp4 upload करें।")

    count = int(os.getenv("SHORTS_COUNT", "10"))
    minimum = int(os.getenv("SHORTS_MIN_SECONDS", "10"))
    maximum = int(os.getenv("SHORTS_MAX_SECONDS", "60"))
    if not 1 <= count <= 10 or not 5 <= minimum < maximum <= 60:
        raise RuntimeError("Shorts संख्या 1–10 और अवधि 5–60 सेकंड के बीच रखें।")

    source_duration = get_video_duration(VIDEO)
    print(f"Source video duration: {source_duration:.3f} seconds")
    clips = load_and_validate_manifest(source_duration, count, minimum, maximum)
    print(f"Manifest validated: {len(clips)} Shorts; no transcript or AI API required.")

    if OUTPUT.exists():
        for old_file in OUTPUT.iterdir():
            if old_file.is_file():
                old_file.unlink()
    OUTPUT.mkdir(exist_ok=True)

    manifest = {
        "source_video": VIDEO.name,
        "clip_selection_source": "ChatGPT-prepared shorts_manifest.json",
        "processing": "FFmpeg only; no external AI APIs",
        "shorts": []
    }

    for index, clip in enumerate(clips, 1):
        start = clip["start_seconds"]
        end = clip["end_seconds"]
        duration = end - start

        srt_path = OUTPUT / f"short_{index:02d}.srt"
        write_srt(srt_path, clip["subtitles"])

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

        print(
            f"Creating Short {index}/{count}: "
            f"{start:.2f}s–{end:.2f}s ({duration:.2f}s)"
        )
        run([
            "ffmpeg", "-y", "-i", str(VIDEO), "-ss", f"{start:.3f}",
            "-t", f"{duration:.3f}", "-vf", video_filter,
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-movflags", "+faststart", str(mp4_path)
        ])
        validate_video(mp4_path)

        manifest["shorts"].append({
            "file": mp4_path.name,
            "subtitle_file": srt_path.name,
            "start_seconds": start,
            "end_seconds": end,
            "title": clip["title"],
            "description": clip["description"]
        })

    if len(manifest["shorts"]) != count:
        raise RuntimeError("सभी Shorts validate नहीं हुए; ZIP creation रोक दी गई।")

    (OUTPUT / "metadata.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with zipfile.ZipFile("youtube_shorts_package.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(OUTPUT.iterdir()):
            if file.is_file():
                archive.write(file, file.name)

    print(f"{count} Shorts सफलतापूर्वक तैयार। ZIP: youtube_shorts_package.zip")


if __name__ == "__main__":
    main()
