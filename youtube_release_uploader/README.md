# BhagvadGita Release Uploader

This is a separate, standalone workflow. It does not import, call, edit, or trigger
Shorts Creator code.

## Schedule

Runs daily at 06:00 India Standard Time (00:30 UTC), and can also be started manually.

## Selection rules

- Only channel uploads whose title begins with the exact, case-sensitive prefix
  `BhagvadGita` are eligible.
- Only uploads from the last 36 hours are considered.
- The last successfully uploaded YouTube video ID is stored as
  `bhagvadgita_download_state.json` in the `Friday` Release to prevent duplicates.
- If no eligible video exists, nothing in the Release is changed.

## Video quality and integrity

- Prefer 1080p; accept 720p as the minimum.
- MP4 container, H.264 video, AAC audio.
- Original frame rate is retained; no unnecessary re-encoding is performed.
- ffprobe verifies container, duration, streams, codecs, and minimum resolution.
- Empty, truncated, corrupt, audio-less, or video-less downloads are rejected.

## Release asset handling

- The current asset name remains `source.mp4`.
- Before replacing an existing `source.mp4`, the workflow downloads it, verifies its
  byte size, uploads a timestamped backup, and verifies that backup in the Release.
- Timestamped backups are retained for 48 hours, then removed.
- `shorts_manifest.json`, Shorts ZIPs, and all other Release assets are not changed.
- The workflow does not start Shorts Creator.

## Important compatibility note

Shorts Creator consumes **both** `source.mp4` and `shorts_manifest.json`.
This uploader intentionally does not edit the manifest because the requested scope
is video-only. Therefore, before manually running Shorts Creator against a newly
uploaded BhagvadGita source, ensure the manifest has been prepared for that exact
video. This workflow does not change or disable the existing Shorts Creator workflow.

## Concurrency / non-interference

This workflow uses its own concurrency group and does not edit the existing
`daily-live.yml`, `shorts_processor.py`, or `download_release_assets.py`.
