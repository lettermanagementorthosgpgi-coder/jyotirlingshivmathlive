import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import quote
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


def main():
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        raise RuntimeError("Release tag नहीं मिला। Workflow में release_tag दें।")

    token = os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    if not token or not repository:
        raise RuntimeError("GITHUB_TOKEN या GITHUB_REPOSITORY उपलब्ध नहीं है।")

    tag = sys.argv[1].strip()
    owner, name = repository.split("/", 1)
    release_url = (
        f"https://api.github.com/repos/{owner}/{name}/releases/tags/{quote(tag, safe='')}"
    )
    release = json.loads(api_get(release_url, token))
    assets = release.get("assets", [])

    videos = [a for a in assets if Path(a.get("name", "")).suffix.lower() == ".mp4"]
    manifests = [
        a for a in assets
        if Path(a.get("name", "")).name.lower() == MANIFEST_NAME
    ]

    if len(videos) != 1:
        raise RuntimeError(
            f"Release '{tag}' में ठीक एक MP4 होना चाहिए; {len(videos)} मिला।"
        )
    if len(manifests) != 1:
        raise RuntimeError(
            f"Release '{tag}' में ठीक एक {MANIFEST_NAME} होना चाहिए; "
            f"{len(manifests)} मिला। अब Transcript file की जरूरत नहीं है।"
        )

    if INPUT_DIR.exists():
        shutil.rmtree(INPUT_DIR)
    INPUT_DIR.mkdir(parents=True)

    selected = [(videos[0], "source.mp4"), (manifests[0], MANIFEST_NAME)]
    for asset, destination_name in selected:
        print(f"Downloading {asset['name']} ({asset.get('size', 0)} bytes)")
        data = api_get(asset["url"], token, binary=True)
        destination = INPUT_DIR / destination_name
        destination.write_bytes(data)
        if destination.stat().st_size != int(asset.get("size", destination.stat().st_size)):
            raise RuntimeError(f"{asset['name']} का download अधूरा है; size mismatch.")

    print(f"Release '{tag}' से source.mp4 और {MANIFEST_NAME} सफलतापूर्वक प्राप्त हुए।")


if __name__ == "__main__":
    main()
