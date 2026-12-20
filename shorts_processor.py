import json
import os
import subprocess
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import quote
import re
from PIL import Image, ImageDraw, ImageFont, features

INPUT = Path("shorts_input")
VIDEO = INPUT / "source.mp4"
MANIFEST_PATH = INPUT / "shorts_manifest.json"
OUTPUT = Path("shorts_output")


def run(command, timeout=1500):
    print("FFmpeg started; maximum time for this Short: 25 minutes.", flush=True)
    try:
        subprocess.run(command, check=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"FFmpeg timed out after {timeout // 60} minutes; completed Shorts are retained.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"FFmpeg failed with exit code {exc.returncode}.") from exc


def get_completed_short_numbers():
    """Read completed per-Short ZIPs already stored in the selected GitHub Release."""
    token = os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    tag = os.getenv("RELEASE_TAG")
    if not token or not repository or not tag:
        raise RuntimeError("GITHUB_TOKEN, GITHUB_REPOSITORY and RELEASE_TAG are required.")
    owner, name = repository.split("/", 1)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Jyotirling-Shivmath-Shorts-Creator"
    }
    request = Request(
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{quote(tag, safe='')}",
        headers=headers
    )
    with urlopen(request, timeout=60) as response:
        release = json.loads(response.read())
    completed = set()
    for asset in release.get("assets", []):
        match = re.fullmatch(r"short_(\\d{2})_package\\.zip", asset.get("name", ""))
        if match and int(asset.get("size", 0)) > 0:
            completed.add(int(match.group(1)))
    return completed


def upload_release_asset(path):
    token = os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    tag = os.getenv("RELEASE_TAG")
    if not token or not repository or not tag:
        raise RuntimeError("GITHUB_TOKEN, GITHUB_REPOSITORY and RELEASE_TAG are required for downloads.")
    owner, name = repository.split("/", 1)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Jyotirling-Shivmath-Shorts-Creator"
    }
    request = Request(
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{quote(tag, safe='')}",
        headers=headers
    )
    with urlopen(request, timeout=60) as response:
        release = json.loads(response.read())
    existing = next((a for a in release.get("assets", []) if a.get("name") == path.name), None)
    if existing:
        delete = Request(
            f"https://api.github.com/repos/{owner}/{name}/releases/assets/{existing['id']}",
            headers=headers, method="DELETE"
        )
        with urlopen(delete, timeout=60):
            pass
    upload_url = release["upload_url"].split("{", 1)[0] + "?name=" + quote(path.name)
    upload_headers = dict(headers)
    upload_headers["Content-Type"] = "application/zip"
    upload = Request(upload_url, data=path.read_bytes(), headers=upload_headers, method="POST")
    with urlopen(upload, timeout=300) as response:
        response.read()
    print(f"DOWNLOAD READY: {path.name} ({path.stat().st_size / (1024*1024):.2f} MB)", flush=True)


def make_zip(zip_path, files):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            archive.write(file, file.name)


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
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,pix_fmt,profile,sample_rate,channels,width,height",
         "-of", "json", str(path)],
        capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(f"MP4 validation failed: {path.name}")
    streams = json.loads(result.stdout).get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError(
            f"{path.name} has no valid video/audio stream; refusing to package it."
        )
    if video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p":
        raise RuntimeError(
            f"{path.name} is not player-compatible H.264 yuv420p "
            f"(codec={video.get('codec_name')}, pix_fmt={video.get('pix_fmt')})."
        )
    if video.get("width") != 720 or video.get("height") != 1280:
        raise RuntimeError(
            f"{path.name} has incorrect dimensions "
            f"({video.get('width')}x{video.get('height')}); expected 720x1280."
        )
    if audio.get("codec_name") != "aac":
        raise RuntimeError(
            f"{path.name} audio is not AAC (codec={audio.get('codec_name')})."
        )


def format_srt_time(value):
    ms = max(0, int(round(value * 1000)))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def load_and_validate_manifest(source_duration, start_number, end_number, minimum, maximum):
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
    if not 1 <= start_number <= end_number <= 10:
        raise RuntimeError("Short range 1–10 के भीतर रखें; शुरुआत की संख्या अंत से बड़ी नहीं हो सकती।")
    if len(clips) < end_number:
        raise RuntimeError(
            f"Manifest में केवल {len(clips)} Shorts हैं, लेकिन आपने {start_number} से {end_number} माँगे हैं।"
        )
    # Select only the requested manifest range; keep original numbering in output names.
    selected_clips = clips[start_number - 1:end_number]

    validated = []
    for index, item in enumerate(selected_clips, start_number):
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
        chapter_label = str(item.get("chapter_label", item.get("book_label", ""))).strip()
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
            # Subtitle wording is authoritative source text. Do not normalize,
            # strip, transliterate, spell-correct, or otherwise rewrite Unicode text.
            text = cue.get("text")
            if not isinstance(text, str):
                raise RuntimeError(
                    f"Short {index}, subtitle {cue_number}: text JSON string होना चाहिए।"
                )
            if not text.strip():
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
            "subtitles": clean_subtitles,
            "chapter_label": chapter_label,
            "hashtags": item.get("hashtags"),
            "tags": item.get("tags")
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


def _seo_values(value, defaults, prefix=""):
    if value is None or value == "":
        values = list(defaults)
    elif isinstance(value, str):
        values = re.split(r"[,\n]+", value)
    elif isinstance(value, list):
        values = value
    else:
        raise RuntimeError("SEO hashtags/tags manifest में string या list होने चाहिए।")
    cleaned = []
    for item in values:
        item = str(item).strip()
        if not item:
            continue
        if prefix and not item.startswith(prefix):
            item = prefix + item.lstrip("#")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def write_seo_file(path, clip):
    hashtags = _seo_values(
        clip.get("hashtags"),
        ["#शिवपुराण", "#शिवकथा", "#JyotirlingShivmath", "#ShivPuran", "#SanatanDharma"],
        "#"
    )
    default_tags = [
        "शिव पुराण", "शिवपुराण कथा", "शिव कथा", "भगवान शिव",
        "ज्योतिर्लिंग शिवमठ", "बरौली लखनऊ", "Jyotirling Shivmath",
        "Shiv Puran", "Shiv Purana", "Lord Shiva", "Sanatan Dharma",
        "Hindu mythology", "Indian spirituality", "Hindi spiritual discourse"
    ]
    if clip.get("chapter_label"):
        default_tags.extend([clip["chapter_label"], clip["chapter_label"].replace("—", " ").strip()])
    tags = _seo_values(clip.get("tags"), default_tags)
    description = clip["description"].rstrip()
    if hashtags:
        description += "\n\n" + " ".join(hashtags)
    content = (
        "YOUTUBE TITLE\n"
        + clip["title"] + "\n\n"
        + "YOUTUBE DESCRIPTION (copy and paste)\n"
        + description + "\n\n"
        + "HASHTAGS\n"
        + " ".join(hashtags) + "\n\n"
        + "YOUTUBE TAGS — LOCAL + INTERNATIONAL (comma-separated)\n"
        + ", ".join(tags) + "\n"
    )
    path.write_text(content, encoding="utf-8")



def render_branding_png(path, chapter_label="", width=720, height=1280):
    """Render prominent Hindi temple branding over the source video."""
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    latin_font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    hindi_font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    gold = (245, 211, 139, 255)
    ivory = (255, 250, 235, 255)
    shadow = (25, 16, 10, 235)
    saffron = (224, 126, 35, 255)

    def centered(label, font, y, fill, stroke=2, stroke_fill=shadow, language=None):
        bounds = draw.textbbox((0, 0), label, font=font, stroke_width=stroke,
                               language=language)
        x = (width - (bounds[2] - bounds[0])) / 2
        draw.text((x, y), label, font=font, fill=fill,
                  stroke_width=stroke, stroke_fill=stroke_fill,
                  language=language)

    # Prominent devotional heading: bright ivory with saffron outline,
    # larger than before so it remains clear over varied footage.
    om_font = ImageFont.truetype(latin_font_path, 42)
    centered("OM NAMAH SHIVAY", om_font, 25, ivory, 3, saffron)

    # One-line Hindi identity. Start at 4x the former 17px size and
    # reduce only as much as necessary to keep the full line inside 720px.
    hindi_label = "ज्योतिर्लिंग शिवमठ — बरौली — लखनऊ"
    font_size = 68
    while font_size > 24:
        brand_font = ImageFont.truetype(
            hindi_font_path, font_size, layout_engine=ImageFont.Layout.RAQM
        )
        bounds = draw.textbbox((0, 0), hindi_label, font=brand_font,
                               stroke_width=2, language="hi")
        if bounds[2] - bounds[0] <= width - 28:
            break
        font_size -= 2
    centered(hindi_label, brand_font, 83, gold, 2, shadow, "hi")

    # Prominent black lower nameplate, matching the previously approved look.
    draw.rounded_rectangle((18, 1115, width - 18, 1262), radius=22,
                           fill=(0, 0, 0, 242),
                           outline=(245, 211, 139, 240), width=3)
    draw.rounded_rectangle((27, 1124, width - 27, 1253), radius=17,
                           outline=(226, 165, 76, 200), width=1)
    name_font = ImageFont.truetype(latin_font_path, 32)
    role_font = ImageFont.truetype(latin_font_path, 24)
    centered("RAJESH KUMAR TIWARI", name_font, 1143, gold, 2)
    centered("Mahant Jyotirling Shivmath", role_font, 1198, ivory, 2)

    # Keep the same delicate perimeter frame.
    draw.rounded_rectangle((12, 12, width - 12, height - 12), radius=18,
                           outline=(245, 211, 139, 150), width=2)
    image.save(path)


def render_contact_banner(path, width=720, height=44):
    """Render a readable fixed contact strip using RAQM-shaped Hindi text."""
    if not features.check_feature("raqm"):
        raise RuntimeError("Pillow RAQM support is required for Hindi contact text.")
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, width - 2, height - 2), radius=10,
                           fill=(0, 0, 0, 242),
                           outline=(245, 211, 139, 235), width=2)
    text = "निःशुल्क शिवपुराण कथा के लिए संपर्क करें: 9794810005"
    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    font = ImageFont.truetype(font_path, 23, layout_engine=ImageFont.Layout.RAQM)
    bounds = draw.textbbox((0, 0), text, font=font, stroke_width=1, language="hi")
    text_width = bounds[2] - bounds[0]
    if text_width > width - 18:
        font = ImageFont.truetype(font_path, 19, layout_engine=ImageFont.Layout.RAQM)
        bounds = draw.textbbox((0, 0), text, font=font, stroke_width=1, language="hi")
        text_width = bounds[2] - bounds[0]
    x = (width - text_width) / 2 - bounds[0]
    y = (height - (bounds[3] - bounds[1])) / 2 - bounds[1]
    draw.text((x, y), text, font=font, fill=(255, 248, 226, 255),
              stroke_width=1, stroke_fill=(115, 66, 20, 255), language="hi")
    image.save(path)


def render_contact_scroll_strip(path, height=44):
    """Render a seamless repeating Hindi contact ticker for right-to-left scrolling."""
    if not features.check_feature("raqm"):
        raise RuntimeError("Pillow RAQM support is required for Hindi contact text.")
    text = "निःशुल्क शिवपुराण कथा के लिए संपर्क करें: 9794810005"
    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    font = ImageFont.truetype(font_path, 23, layout_engine=ImageFont.Layout.RAQM)
    probe = Image.new("RGBA", (10, height), (0, 0, 0, 0))
    probe_draw = ImageDraw.Draw(probe)
    bounds = probe_draw.textbbox((0, 0), text, font=font, stroke_width=1, language="hi")
    text_width = bounds[2] - bounds[0]
    tile_width = text_width + 64
    # Two identical tiles allow a seamless wrap-around loop.
    strip_width = tile_width * 2
    image = Image.new("RGBA", (strip_width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, strip_width, height), fill=(0, 0, 0, 246))
    for tile in range(2):
        x = tile * tile_width + (tile_width - text_width) / 2 - bounds[0]
        y = (height - (bounds[3] - bounds[1])) / 2 - bounds[1]
        draw.text((x, y), text, font=font, fill=(255, 248, 226, 255),
                  stroke_width=1, stroke_fill=(115, 66, 20, 255), language="hi")
    image.save(path)


def render_subtitle_png(path, text, width=720, height=1280):
    """Render Devanagari with HarfBuzz/FriBidi through Pillow's RAQM engine."""
    if not features.check_feature("raqm"):
        raise RuntimeError(
            "Pillow RAQM support is required for correct Hindi shaping "
            "(matras and conjunct letters)."
        )
    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not Path(font_path).is_file():
        raise RuntimeError(f"Required Hindi font not found: {font_path}")

    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font_size = 64
    max_text_width = width - 60
    words = text.split()

    while font_size >= 44:
        font = ImageFont.truetype(
            font_path, font_size, layout_engine=ImageFont.Layout.RAQM
        )
        lines = []
        current = ""
        fits = True
        for word in words:
            candidate = f"{current} {word}".strip()
            if draw.textlength(candidate, font=font, language="hi") <= max_text_width:
                current = candidate
            else:
                if not current:
                    fits = False
                    break
                lines.append(current)
                current = word
                if draw.textlength(current, font=font, language="hi") > max_text_width:
                    fits = False
                    break
        if fits:
            if current:
                lines.append(current)
            line_height = font_size + 18
            if len(lines) <= 4 and len(lines) * line_height <= 360:
                break
        font_size -= 2
    else:
        raise RuntimeError("Hindi subtitle is too long to render clearly.")

    y = 735
    for line in lines:
        bounds = draw.textbbox(
            (0, 0), line, font=font, stroke_width=5, language="hi"
        )
        line_width = bounds[2] - bounds[0]
        x = (width - line_width) / 2 - bounds[0]
        draw.text(
            (x, y - bounds[1]), line, font=font,
            fill=(255, 255, 255, 255),
            stroke_width=5, stroke_fill=(0, 0, 0, 255),
            language="hi"
        )
        y += line_height

    image.save(path)


def main():
    if not VIDEO.is_file():
        raise RuntimeError("shorts_input/source.mp4 नहीं मिली। Release में source.mp4 upload करें।")

    start_number = int(os.getenv("SHORTS_START_NUMBER", "1"))
    end_number = int(os.getenv("SHORTS_END_NUMBER", "10"))
    minimum = int(os.getenv("SHORTS_MIN_SECONDS", "10"))
    maximum = int(os.getenv("SHORTS_MAX_SECONDS", "180"))
    if not 1 <= start_number <= end_number <= 10 or not 5 <= minimum < maximum <= 180:
        raise RuntimeError("Short range 1–10 के भीतर और अवधि 5–180 सेकंड के बीच रखें।")

    selected_count = end_number - start_number + 1
    source_duration = get_video_duration(VIDEO)
    print(f"Source video duration: {source_duration:.3f} seconds", flush=True)
    clips = load_and_validate_manifest(source_duration, start_number, end_number, minimum, maximum)
    print(
        f"Manifest validated: Shorts {start_number}–{end_number} "
        f"({len(clips)} selected); JSON timestamps retained; no transcript or AI API required.",
        flush=True
    )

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

    completed_numbers = get_completed_short_numbers()
    already_done = sorted(n for n in completed_numbers if start_number <= n <= end_number)
    if already_done:
        print(
            "RESUME CHECK: already completed Shorts will be skipped: "
            + ", ".join(f"{n:02d}" for n in already_done),
            flush=True
        )
    pending_numbers = [n for n in range(start_number, end_number + 1)
                       if n not in completed_numbers]
    print(
        f"RESUME PLAN: {len(already_done)} already complete; "
        f"{len(pending_numbers)} Shorts left in requested range.",
        flush=True
    )

    for index, clip in enumerate(clips, start_number):
        if index in completed_numbers:
            print(f"SKIPPED Short {index:02d}: completed ZIP already exists in Release.", flush=True)
            continue
        start = clip["start_seconds"]
        end = clip["end_seconds"]
        duration = end - start

        srt_path = OUTPUT / f"short_{index:02d}.srt"
        write_srt(srt_path, clip["subtitles"])

        # Render Hindi text to transparent PNG layers with RAQM (HarfBuzz +
        # FriBidi). This shapes Devanagari matras and conjuncts before FFmpeg
        # composites the images; transcript wording is not spell-corrected or
        # otherwise rewritten.
        mp4_path = OUTPUT / f"short_{index:02d}.mp4"
        layer_dir = OUTPUT / f".subtitle_layers_{index:02d}"
        layer_dir.mkdir(exist_ok=True)
        brand_path = layer_dir / "fixed_branding.png"
        contact_static_path = layer_dir / "contact_static.png"
        contact_scroll_path = layer_dir / "contact_scroll.png"
        render_branding_png(brand_path, clip.get("chapter_label", ""))
        render_contact_banner(contact_static_path)
        render_contact_scroll_strip(contact_scroll_path)
        ffmpeg_command = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "info",
            "-stats_period", "10", "-ss", f"{start:.3f}", "-i", str(VIDEO),
            "-loop", "1", "-framerate", "25", "-i", str(brand_path),
            "-loop", "1", "-framerate", "25", "-i", str(contact_static_path),
            "-loop", "1", "-framerate", "25", "-i", str(contact_scroll_path)
        ]
        for cue_number, cue in enumerate(clip["subtitles"], 1):
            layer_path = layer_dir / f"cue_{cue_number:03d}.png"
            render_subtitle_png(layer_path, cue["text"])
            ffmpeg_command.extend([
                "-loop", "1", "-framerate", "25", "-i", str(layer_path)
            ])

        # Contact strip: static for the first 3 seconds, scrolls right-to-left
        # through the middle, then stays static for the final 3 seconds.
        middle_end = max(3.001, duration - 3.0)
        scroll_distance = duration - 6.0
        if scroll_distance <= 0:
            raise RuntimeError("Contact-strip timing requires a Short longer than 6 seconds.")
        filter_parts = [
            # Normalize every source to the proven 720x1280 vertical canvas
            # before compositing the 720x1280 branding/subtitle layers.
            "[0:v]scale=720:1280:flags=lanczos,setsar=1[base]",
            "[base][1:v]overlay=0:0:format=auto[vbrand]",
            f"[vbrand][2:v]overlay=0:1066:format=auto:"
            f"enable='lt(t,3)+gte(t,{middle_end:.3f})'[vstatic]",
            f"[vstatic][3:v]overlay=x='-mod((t-3)*w/2/{scroll_distance:.3f},w/2)':y=1066:"
            f"format=auto:enable='between(t,3,{middle_end:.3f})'[vcontact]"
        ]
        previous_video = "vcontact"
        for cue_number, cue in enumerate(clip["subtitles"], 1):
            next_video = f"v{cue_number}"
            input_index = cue_number + 3
            filter_parts.append(
                f"[{previous_video}][{input_index}:v]"
                f"overlay=0:0:format=auto:"
                f"enable='between(t,{cue['start_seconds']:.3f},{cue['end_seconds']:.3f})'"
                f"[{next_video}]"
            )
            previous_video = next_video

        ffmpeg_command.extend([
            "-filter_complex", ";".join(filter_parts),
            "-map", f"[{previous_video}]", "-map", "0:a:0?",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "2",
            "-profile:v", "high", "-level:v", "4.1", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-profile:a", "aac_low", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(mp4_path)
        ])

        print(
            f"Creating Short {index}/{end_number}: "
            f"{start:.2f}s–{end:.2f}s ({duration:.2f}s)", flush=True
        )
        run(ffmpeg_command)
        for layer in layer_dir.glob("*.png"):
            layer.unlink()
        layer_dir.rmdir()
        validate_video(mp4_path)
        size_bytes = mp4_path.stat().st_size
        seo_path = OUTPUT / f"short_{index:02d}_SEO.txt"
        write_seo_file(seo_path, clip)
        short_meta_path = OUTPUT / f"short_{index:02d}_metadata.json"
        short_meta_path.write_text(json.dumps({
            "short_number": index, "title": clip["title"], "description": clip["description"],
            "hashtags": _seo_values(clip.get("hashtags"),
                ["#शिवपुराण", "#शिवकथा", "#JyotirlingShivmath", "#ShivPuran", "#SanatanDharma"], "#"),
            "tags": _seo_values(clip.get("tags"), [
                "शिव पुराण", "शिवपुराण कथा", "शिव कथा", "भगवान शिव",
                "ज्योतिर्लिंग शिवमठ", "बरौली लखनऊ", "Jyotirling Shivmath",
                "Shiv Puran", "Shiv Purana", "Lord Shiva", "Sanatan Dharma",
                "Hindu mythology", "Indian spirituality", "Hindi spiritual discourse"
            ]),
            "seo_file": seo_path.name,
            "video_file": mp4_path.name, "subtitle_file": srt_path.name, "size_bytes": size_bytes
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        individual_zip = OUTPUT / f"short_{index:02d}_package.zip"
        make_zip(individual_zip, [mp4_path, srt_path, short_meta_path, seo_path])
        upload_release_asset(individual_zip)
        print(
            f"COMPLETED Short {index}/{end_number} | "
            f"{index-start_number+1} done in this run | {end_number-index} remaining | "
            f"{round((index-start_number+1)*100/selected_count)}% | "
            f"{mp4_path.name} | {size_bytes/(1024*1024):.2f} MB",
            flush=True
        )

        manifest["shorts"].append({
            "file": mp4_path.name,
            "subtitle_file": srt_path.name,
            "start_seconds": start,
            "end_seconds": end,
            "title": clip["title"],
            "description": clip["description"],
            "seo_file": f"short_{index:02d}_SEO.txt",
            "hashtags": _seo_values(clip.get("hashtags"),
                ["#शिवपुराण", "#शिवकथा", "#JyotirlingShivmath", "#ShivPuran", "#SanatanDharma"], "#"),
            "tags": _seo_values(clip.get("tags"), [
                "शिव पुराण", "शिवपुराण कथा", "शिव कथा", "भगवान शिव",
                "ज्योतिर्लिंग शिवमठ", "बरौली लखनऊ", "Jyotirling Shivmath",
                "Shiv Puran", "Shiv Purana", "Lord Shiva", "Sanatan Dharma",
                "Hindu mythology", "Indian spirituality", "Hindi spiritual discourse"
            ])
        })

    expected_new_count = len(pending_numbers)
    if len(manifest["shorts"]) != expected_new_count:
        raise RuntimeError(
            f"इस run में {len(manifest['shorts'])}/{expected_new_count} नए Shorts बने; "
            "ZIP creation रोक दी गई।"
        )

    (OUTPUT / "metadata.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    make_zip(Path("youtube_shorts_package.zip"), [p for p in sorted(OUTPUT.iterdir()) if p.is_file() and not p.name.endswith("_package.zip")])
    upload_release_asset(Path("youtube_shorts_package.zip"))
    print(
        f"Shorts {start_number}–{end_number} सफलतापूर्वक तैयार। "
        f"इस run में {selected_count} Shorts बने। ZIP: youtube_shorts_package.zip",
        flush=True
    )


if __name__ == "__main__":
    main()
