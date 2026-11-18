# jyotirlingshivmathlive

Live streaming code for Jyotirling Shiv Math.

## Create YouTube Shorts (separate action)

1. Open **Actions → Jyotirling Shivmath Live Scheduler → Run workflow**.
2. Choose action **create_shorts_from_youtube**.
3. Enter the 11-character ID of a video owned by the connected YouTube account.
4. Choose the number of Shorts (1–10) and duration (5–60 seconds).
5. Run the workflow and download the **youtube-shorts** artifact ZIP.

The Shorts path is isolated: it does not create, update, schedule, or advance Live broadcasts and does not change Live Scheduler progress.

It first tries to download Hindi captions through the authenticated YouTube API. If no Hindi caption track is downloadable, it extracts audio and uses the configured OpenAI Whisper transcription endpoint. The existing Cloudflare → OpenAI → Gemini text-AI fallback is used for caption proofreading and clip selection.

Each Short is rendered as 9:16 with the original landscape video centered without cropping; a blurred duplicate fills the vertical background. The ZIP contains MP4, timed SRT subtitles, and metadata JSON.

Notes:
- The connected YouTube OAuth account must own or have caption-download permission for the video.
- The source video must be downloadable by yt-dlp (public/unlisted videos are the expected path; private/restricted videos may fail).
- If AI cannot return valid complete-thought clips and synchronized caption cues, the run stops rather than producing misleading or unsynchronized captions.
