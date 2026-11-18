# jyotirlingshivmathlive

Live streaming code for Jyotirling Shivmath. The existing Live Scheduler actions and settings remain separate from the Shorts action.

## Create Shorts from your daily uploads

### 1. Upload two files to `shorts_input/`

Use these exact names/locations:

- Original video: `shorts_input/source.mp4`
- Transcript: one timestamped file in the same folder, with extension `.srt`, `.vtt`, or `.sbv`

Keep only one transcript file in the folder for each run. The transcript must contain timestamps. A plain text transcript without timestamps cannot be matched reliably to the video.

### 2. Run the workflow

1. Open **Actions → Jyotirling Shivmath Live Scheduler → Run workflow**.
2. Choose **create_shorts_from_youtube** (the action name is retained; it now works only with your uploaded files).
3. Select the number of Shorts and duration, then run.
4. When the run finishes, open its **youtube-shorts** artifact and download the ZIP.

### What the Shorts action does

- Uses only the MP4 and timestamped transcript you uploaded to this repository.
- Uses the existing Cloudflare → OpenAI → Gemini text-AI fallback to select complete, meaningful clips and create Hindi titles/descriptions.
- Uses the original transcript wording for synchronized subtitles; it does not invent or rewrite subtitle text.
- Cuts the supplied MP4 and renders each Short in 9:16. The original landscape picture remains centered without cropping, with a blurred duplicate filling the vertical background.
- Packages MP4 files, SRT subtitles, and metadata JSON into one ZIP.

It does **not** download videos or captions from YouTube, call the YouTube API, or run Whisper. It does not create, update, schedule, or advance Live broadcasts and does not change Live Scheduler progress.

### Important upload-size note

GitHub's browser upload is limited to 25 MB per file, and GitHub blocks ordinary repository files larger than 100 MB. If your MP4 is larger than 25 MB, the GitHub website may not accept it; if it is over 100 MB, it cannot be committed as a normal repository file. In that case, use Git LFS or a separate file-storage upload method before running the workflow.
