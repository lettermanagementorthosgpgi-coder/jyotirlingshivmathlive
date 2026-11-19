import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

INPUT_DIR = Path("shorts_input")
MANIFEST_NAME = "shorts_manifest.json"


def api_get(url, token, binary=False):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Jyotirling-Shivmath-Shorts-Creator",
    }
    request = Request(url, headers=headers)
    with urlopen(request, timeout=180) as response:
        return response.read()


def validate_youtube_url(url):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    allowed = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if parsed.scheme not in {"http", "https"} or host not in allowed:
        raise RuntimeError("कृपया youtube.com या youtu.be का सही वीडियो लिंक दें।")
    if not parsed.path or parsed.path == "/":
        raise RuntimeError("YouTube वीडियो लिंक अधूरा है।")


def download_youtube_video(url):
    validate_youtube_url(url)
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_template = str(INPUT_DIR / "source.%(ext)s")
    cookies = os.getenv("YOUTUBE_COOKIES", "").strip()
    if not cookies:
        raise RuntimeError(
            "YouTube ने GitHub runner को bot-check पर रोक दिया। "
            "Repository Settings > Secrets and variables > Actions में "
            "YOUTUBE_COOKIES नाम का secret जोड़ें (Netscape cookies file का पूरा text)।"
        )

    cookies_path = INPUT_DIR / "youtube_cookies.txt"
    if not (cookies.startswith("# Netscape") or cookies.startswith("# HTTP Cookie")):
        raise RuntimeError(
            "YOUTUBE_COOKIES secret का format सही नहीं है। "
            "YouTube से export की गई Netscape format cookies file का पूरा text दें।"
        )
    cookies_path.write_text(cookies + "\n", encoding="utf-8")
    command = [
        sys.executable, "-m", "yt_dlp",
        "--cookies", str(cookies_path),
        "--js-runtimes", "deno",
        "--remote-components", "ejs:github",
        "--no-playlist",
        "--format", "bv*+ba/b",
        "--merge-output-format", "mp4",
        "--remux-video", "mp4",
        "--output", output_template,
        url,
    ]
    print("YouTube वीडियो डाउनलोड शुरू हो रहा है (private cookies सुरक्षित रूप से उपयोग होंगी)...")
    try:
        subprocess.run(command, check=True)
    finally:
        cookies_path.unlink(missing_ok=True)

    video = INPUT_DIR / "source.mp4"
    if not video.is_file() or video.stat().st_size == 0:
        candidates = [
            p for p in INPUT_DIR.glob("source.*")
            if p.is_file() and p.suffix.lower() in {".mkv", ".webm", ".mov"}
        ]
        if len(candidates) == 1:
            video = candidates[0]
        else:
            raise RuntimeError("YouTube डाउनलोड के बाद वीडियो फ़ाइल नहीं मिली।")
    if video != INPUT_DIR / "source.mp4":
        video.rename(INPUT_DIR / "source.mp4")
    print(f"YouTube वीडियो डाउनलोड पूरा: {INPUT_DIR / 'source.mp4'}")


def download_manifest(tag, token, repository):
    owner, name = repository.split("/", 1)
    release_url = (
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{quote(tag, safe='')}"
    )
    release = json.loads(api_get(release_url, token))
    manifests = [
        asset for asset in release.get("assets", [])
        if Path(asset.get("name", "")).name.lower() == MANIFEST_NAME
    ]
    if len(manifests) != 1:
        raise RuntimeError(
            f"Release '{tag}' में ठीक एक {MANIFEST_NAME} होना चाहिए; "
            f"{len(manifests)} मिला।"
        )

    asset = manifests[0]
    print(f"Manifest डाउनलोड हो रहा है: {asset['name']}")
    data = api_get(asset["url"], token, binary=True)
    destination = INPUT_DIR / MANIFEST_NAME
    destination.write_bytes(data)
    if destination.stat().st_size != int(asset.get("size", destination.stat().st_size)):
        raise RuntimeError("Manifest का download अधूरा है; size mismatch.")


def main():
    if len(sys.argv) < 3:
        raise RuntimeError(
            "YouTube URL और manifest वाले GitHub Release tag दोनों आवश्यक हैं।"
        )

    tag = sys.argv[1].strip()
    youtube_url = sys.argv[2].strip()
    token = os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    if not token or not repository:
        raise RuntimeError("GITHUB_TOKEN या GITHUB_REPOSITORY उपलब्ध नहीं है।")

    if INPUT_DIR.exists():
        shutil.rmtree(INPUT_DIR)
    INPUT_DIR.mkdir(parents=True)

    download_manifest(tag, token, repository)
    download_youtube_video(youtube_url)
    print("वीडियो और Shorts manifest दोनों तैयार हैं।")


if __name__ == "__main__":
    main()
