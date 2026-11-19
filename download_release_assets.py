import json
import os
import shutil
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote

INPUT_DIR = Path("shorts_input")
VIDEO_NAME = "source.mp4"
MANIFEST_NAME = "shorts_manifest.json"


def api_get(url, token):
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/octet-stream",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Jyotirling-Shivmath-Shorts-Creator",
        },
    )
    with urlopen(request, timeout=600) as response:
        return response.read()


def download_release_asset(release, expected_name, destination, token):
    matches = [
        asset for asset in release.get("assets", [])
        if Path(asset.get("name", "")).name.lower() == expected_name.lower()
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Release में ठीक एक {expected_name} होना चाहिए; {len(matches)} मिला।"
        )

    asset = matches[0]
    expected_size = int(asset.get("size", 0))
    print(f"{expected_name} डाउनलोड हो रही है ({expected_size / (1024 * 1024):.1f} MB)...")
    data = api_get(asset["url"], token)
    if not data:
        raise RuntimeError(f"{expected_name} खाली डाउनलोड हुई।")
    if expected_size and len(data) != expected_size:
        raise RuntimeError(
            f"{expected_name} अधूरी डाउनलोड हुई: {len(data)} / {expected_size} bytes."
        )
    destination.write_bytes(data)
    print(f"डाउनलोड पूरा: {destination} ({len(data)} bytes)")


def main():
    if len(os.sys.argv) < 2:
        raise RuntimeError("GitHub Release tag देना आवश्यक है।")

    tag = os.sys.argv[1].strip()
    token = os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    if not token or not repository:
        raise RuntimeError("GITHUB_TOKEN या GITHUB_REPOSITORY उपलब्ध नहीं है।")

    owner, name = repository.split("/", 1)
    release_url = (
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{quote(tag, safe='')}"
    )
    request = Request(
        release_url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Jyotirling-Shivmath-Shorts-Creator",
        },
    )
    with urlopen(request, timeout=60) as response:
        release = json.loads(response.read())

    if INPUT_DIR.exists():
        shutil.rmtree(INPUT_DIR)
    INPUT_DIR.mkdir(parents=True)

    download_release_asset(release, VIDEO_NAME, INPUT_DIR / VIDEO_NAME, token)
    download_release_asset(
        release, MANIFEST_NAME, INPUT_DIR / MANIFEST_NAME, token
    )
    print("अपलोड की गई MP4 और Shorts manifest तैयार हैं। YouTube से कोई डाउनलोड नहीं किया गया।")


if __name__ == "__main__":
    main()
