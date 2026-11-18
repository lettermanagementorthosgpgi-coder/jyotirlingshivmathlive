# jyotirlingshivmathlive

Live streaming code for Jyotirling Shivmath. The existing Live Scheduler actions and settings remain separate from the Shorts action.

## Create Shorts from your daily uploads

### 1. Set up Git LFS once on your Windows computer

GitHub's website upload is limited to 25 MB per file. The original MP4 is therefore stored with Git LFS in this same repository.

1. Install **GitHub Desktop**: https://desktop.github.com/
2. Install **Git LFS**: https://git-lfs.com/
3. In GitHub Desktop, clone this repository:
   https://github.com/lettermanagementorthosgpgi-coder/jyotirlingshivmathlive
4. Open the repository in GitHub Desktop. Ensure Git LFS is installed and available.

### 2. Upload the two daily files to the same folder

Put both files in the local repository's `shorts_input/` folder:

- Original video: `shorts_input/source.mp4`
- Transcript: exactly one timestamped `.sbv`, `.srt`, or `.vtt` file

In GitHub Desktop, review the changed files, write a commit message such as `Add today's Shorts source files`, click **Commit to main**, then click **Push origin**. The MP4 is tracked by Git LFS; the transcript remains a normal small Git file.

Keep only one transcript file in the folder for each run. The transcript must contain timestamps. A plain text transcript without timestamps cannot be matched reliably to the video.

### 3. Run the workflow

1. Open **Actions → Jyotirling Shivmath Live Scheduler → Run workflow**.
2. Choose **create_shorts_from_youtube**.
3. Select the number of Shorts and duration, then run.
4. When the run finishes, open its **youtube-shorts** artifact and download the ZIP.

### What the Shorts action does

- Uses only the MP4 and timestamped transcript you uploaded to this repository.
- Uses the existing Cloudflare → OpenAI → Gemini text-AI fallback to select complete, meaningful clips and create Hindi titles/descriptions.
- Uses the original transcript wording for synchronized subtitles; it does not invent or rewrite subtitle text.
- Cuts the supplied MP4 and renders each Short in 9:16. The original landscape picture remains centered without cropping, with a blurred duplicate filling the vertical background.
- Packages MP4 files, SRT subtitles, and metadata JSON into one ZIP.

It does **not** download videos or captions from YouTube, call the YouTube API, or run Whisper. It does not create, update, schedule, or advance Live broadcasts and does not change Live Scheduler progress.

### Git LFS usage limits

GitHub Free currently includes 10 GiB of Git LFS storage and 10 GiB of monthly download bandwidth. Every new MP4 version uses storage, and each workflow run downloads the source MP4 again, using bandwidth. For example, a 500 MB source video uses about 500 MB of LFS storage and each workflow run uses about 500 MB of bandwidth. Replacing the video daily can use the free storage allowance quickly. Check GitHub **Settings → Billing and licensing → Usage** before regular daily use; over-quota usage may be blocked or billed depending on the account's budget settings.
