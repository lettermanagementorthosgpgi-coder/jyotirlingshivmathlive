# BhagvadGita Release Uploader

This is a separate, standalone workflow. It does not import, call, edit, or trigger
Shorts Creator code.

## Schedule

Runs daily at 06:00 India Standard Time (00:30 UTC), and can also be started manually.

## Selection rules

- Only channel uploads whose title begins with the exact, case-sensitive prefix
  `BhagvadGita` are eligible.
- Only uploads from the last 36 hours are considered.
- The YouTube video ID is embedded in the MP4 comment metadata, so no JSON/state
  file is needed in the Release to detect duplicates.
- If no eligible video exists, or the latest eligible video is already present,
  the Release is left unchanged.

## Video quality and integrity

- Prefer 1080p; accept 720p as the minimum.
- MP4 container, H.264 video, AAC audio.
- Original frame rate is retained; metadata is added by remuxing streams without
  re-encoding.
- ffprobe verifies container, duration, streams, codecs, and minimum resolution.
- Empty, truncated, corrupt, audio-less, or video-less downloads are rejected.

## Release asset handling

- After a new video is completely downloaded and validated, it is uploaded as
  `source.mp4` to the `Friday` Release.
- The upload is verified by asset name and exact byte size.
- Only after that verification, every other asset in the Release is deleted.
- Final verification requires exactly one Release asset: `source.mp4`.
- No backup MP4, numbered JSON, state JSON, Shorts manifest, ZIP, or other asset
  is retained in the Release.

## Important compatibility note

Shorts Creator consumes both `source.mp4` and `shorts_manifest.json`. This
workflow intentionally removes all Release assets other than `source.mp4`, so
it also removes `shorts_manifest.json`. The existing Shorts Creator code and
workflow are not modified or triggered, but a Shorts Creator run that expects
that manifest will need its manifest prepared separately for the current video.

## Safety / non-interference

- The Release is not cleaned if no eligible new video is found.
- The Release is not cleaned if download or media validation fails.
- Cleanup begins only after the new `source.mp4` has been uploaded and verified.
- This workflow uses its own concurrency group and does not edit
  `daily-live.yml`, `shorts_processor.py`, or `download_release_assets.py`.
