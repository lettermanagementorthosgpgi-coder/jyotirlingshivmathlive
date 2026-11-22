#!/usr/bin/env python3
"""Download the latest eligible BhagvadGita channel upload to a GitHub Release."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

CHANNEL_ID = os.environ["YOUTUBE_CHANNEL_ID"]
RELEASE_TAG = os.getenv("RELEASE_TAG", "Friday")
REPO = os.environ["GITHUB_REPOSITORY"]
PREFIX = "BhagvadGita"  # Exact, case-sensitive title prefix
MAX_AGE_HOURS = 36
MIN_BYTES = 1_000_000
STATE_ASSET = "bhagvadgita_download_state.json"
BACKUP_PREFIX = "source_backup_"
WORK = Path("work")
WORK.mkdir(exist_ok=True)


def run(args, *, capture=False, check=True):
    print("+", " ".join(map(str, args)), flush=True)
    return subprocess.run(
        list(map(str, args)), check=check,
        text=True, capture_output=capture
    )


def release_assets():
    data = run(["gh", "release", "view", RELEASE_TAG, "--repo", REPO,
                "--json", "assets"], capture=True)
    return json.loads(data.stdout).get("assets", [])


def download_asset(name, destination):
    result = run(["gh", "release", "download", RELEASE_TAG, "--repo", REPO,
                  "--pattern", name, "--dir", str(destination.parent)],
                 check=False)
    candidate = destination.parent / name
    if result.returncode != 0 or not candidate.is_file():
        return False
    if candidate != destination:
        candidate.replace(destination)
    return True


def load_state():
    p = WORK / STATE_ASSET
    if download_asset(STATE_ASSET, p):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise RuntimeError("Release download state is corrupt; refusing to guess.")
    return {"last_video_id": None, "last_video_title": None}


def upload_asset(path, *, clobber=False):
    args = ["gh", "release", "upload", RELEASE_TAG, str(path), "--repo", REPO]
    if clobber:
        args.append("--clobber")
    run(args)


def verify_asset(name, expected_size):
    assets = release_assets()
    matches = [a for a in assets if a.get("name") == name]
    if len(matches) != 1 or int(matches[0].get("size", -1)) != expected_size:
        raise RuntimeError(f"Release verification failed for {name}.")


def backup_current_source():
    assets = release_assets()
    old = next((a for a in assets if a.get("name") == "source.mp4"), None)
    if not old:
        print("No existing source.mp4; first upload.", flush=True)
        return
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_name = f"{BACKUP_PREFIX}{stamp}.mp4"
    local = WORK / "source.mp4"
    if not download_asset("source.mp4", local):
        raise RuntimeError("Existing source.mp4 could not be backed up; refusing to replace it.")
    if local.stat().st_size != int(old["size"]):
        raise RuntimeError("Existing source.mp4 backup size mismatch; refusing replacement.")
    backup_path = WORK / backup_name
    shutil.copyfile(local, backup_path)
    upload_asset(backup_path)
    verify_asset(backup_name, backup_path.stat().st_size)
    print(f"Verified 48-hour backup: {backup_name}", flush=True)


def clean_expired_backups():
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)
    for asset in release_assets():
        name = asset.get("name", "")
        match = re.fullmatch(r"source_backup_(\d{8}T\d{6}Z)\.mp4", name)
        if not match:
            continue
        created = dt.datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        if created < cutoff:
            run(["gh", "release", "delete-asset", RELEASE_TAG, name,
                 "--repo", REPO, "--yes"])
            print(f"Removed expired backup: {name}", flush=True)


def probe_video(path):
    if not path.is_file() or path.stat().st_size < MIN_BYTES:
        raise RuntimeError("Downloaded video is empty or implausibly small.")
    result = run([
        "ffprobe", "-v", "error", "-show_entries",
        "format=format_name,duration:stream=codec_type,codec_name,width,height",
        "-of", "json", str(path)
    ], capture=True)
    data = json.loads(result.stdout)
    fmt = data.get("format", {})
    if "mp4" not in fmt.get("format_name", ""):
        raise RuntimeError("Downloaded file is not a valid MP4 container.")
    try:
        if float(fmt.get("duration", 0)) <= 0:
            raise RuntimeError("Video duration is missing or zero.")
    except (TypeError, ValueError):
        raise RuntimeError("Video duration is invalid.")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError("Both video and audio streams are required.")
    if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise RuntimeError("Only H.264 video + AAC audio is accepted.")
    if min(int(video.get("width", 0)), int(video.get("height", 0))) < 720:
        raise RuntimeError("Resolution is below the approved 720p minimum.")
    print(f"Validated MP4: {video.get('width')}x{video.get('height')}, "
          f"H.264/AAC, {path.stat().st_size} bytes", flush=True)


def get_candidate():
    channel_url = f"https://www.youtube.com/channel/{CHANNEL_ID}/videos"
    listing = run(["yt-dlp", "--flat-playlist", "--playlist-end", "50",
                   "--dump-single-json", channel_url], capture=True)
    entries = json.loads(listing.stdout).get("entries", [])
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    candidates = []
    for item in entries:
        title = item.get("title") or ""
        if not title.startswith(PREFIX):
            continue
        video_id = item.get("id")
        if not video_id:
            continue
        info = run(["yt-dlp", "--skip-download", "--dump-single-json",
                    f"https://www.youtube.com/watch?v={video_id}"], capture=True)
        meta = json.loads(info.stdout)
        timestamp = meta.get("release_timestamp") or meta.get("timestamp")
        if not timestamp:
            upload_date = meta.get("upload_date")
            if upload_date:
                timestamp = dt.datetime.strptime(upload_date, "%Y%m%d").replace(
                    tzinfo=dt.timezone.utc).timestamp()
        if timestamp and 0 <= now - float(timestamp) <= MAX_AGE_HOURS * 3600:
            candidates.append((float(timestamp), video_id, meta.get("title") or title))
    return max(candidates, default=None)


def main():
    state = load_state()
    clean_expired_backups()
    candidate = get_candidate()
    if not candidate:
        print("No BhagvadGita-prefixed upload found within the last 36 hours. No Release changes.")
        return
    _, video_id, title = candidate
    if video_id == state.get("last_video_id"):
        print(f"Already uploaded; skipping duplicate: {video_id}")
        return

    output = WORK / "downloaded.%(ext)s"
    format_selector = (
        "bv*[height<=1080][height>=720][vcodec^=avc1]+"
        "ba[acodec^=mp4a]/"
        "b[height<=1080][height>=720][ext=mp4]"
    )
    run(["yt-dlp", "--no-playlist", "--format", format_selector,
         "--merge-output-format", "mp4", "--output", str(output),
         f"https://www.youtube.com/watch?v={video_id}"])
    downloaded = next(WORK.glob("downloaded.*"), None)
    if not downloaded:
        raise RuntimeError("yt-dlp completed without producing a file.")
    probe_video(downloaded)

    # Preserve the old Release video before replacing source.mp4.
    backup_current_source()
    source = WORK / "source.mp4"
    downloaded.replace(source)
    upload_asset(source, clobber=True)
    verify_asset("source.mp4", source.stat().st_size)

    state.update({
        "last_video_id": video_id,
        "last_video_title": title,
        "uploaded_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "release_tag": RELEASE_TAG,
        "asset": "source.mp4",
        "resolution_policy": "prefer 1080p; accept 720p minimum",
        "video_codec": "H.264",
        "audio_codec": "AAC"
    })
    state_path = WORK / STATE_ASSET
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    upload_asset(state_path, clobber=True)
    verify_asset(STATE_ASSET, state_path.stat().st_size)
    print(f"SUCCESS: uploaded {title!r} ({video_id}) as source.mp4", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr, flush=True)
        raise
