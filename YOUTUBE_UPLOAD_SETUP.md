# YouTube Upload Scheduler — Setup

This is an isolated add-on. It does not modify the Shorts creation processor or its existing workflow.

## What it does
- Open `upload_dashboard.html` locally in a browser.
- Enter a GitHub fine-grained personal access token for this private repository.
- Load a Release, then load its `short_XX_package.zip` assets.
- Select any subset of Shorts independently and choose a local date/time for each.
- Confirm that you reviewed the selected clips, then save the queue.
- GitHub Actions checks the queue every five minutes, uploads each selected package, and asks YouTube to publish at the chosen time.
- The video is uploaded as a scheduled private video when its publish time is in the future. YouTube automatically makes it public at that time. Past/current times are uploaded public immediately.

## Required GitHub repository secrets
Add these under Settings → Secrets and variables → Actions:
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`

The refresh token must be authorized for the same YouTube channel and the scope `https://www.googleapis.com/auth/youtube.upload`. Existing OAuth credentials from another project are not copied or assumed to have this scope. Use a Google OAuth client you control and explicitly authorize the upload scope.

## GitHub token used by the dashboard
Create a fine-grained personal access token limited to this repository with:
- Contents: Read and write
- Metadata: Read

The dashboard keeps the token only in the current page memory; it does not write the token into the queue or repository. Do not share the token or paste it into chat.

## Scheduling notes
- Choose publish times at least 15 minutes in the future. GitHub's scheduler checks every five minutes; YouTube handles the actual scheduled public time after the upload is accepted.
- Every Short is independent. Unchecked Shorts are ignored; selected Shorts can be in any order.
- The queue is sorted by each item's own timestamp, not by Short number.
- Keep the repository's Actions enabled. Scheduled workflows may be delayed by GitHub.
- The YouTube Data API must be enabled for the Google Cloud project. The OAuth consent must authorize the correct channel.
- Check Google Cloud Console quota before scheduling a large batch. YouTube currently documents a separate daily video-upload quota bucket; the limit is visible in the project's Quotas page.

## Important
The YouTube API's `status.publishAt` field is only accepted with `privacyStatus=private`. This is YouTube's required internal scheduled state; the creator does not need to manually publish it. YouTube automatically makes the video public at the scheduled time.

The uploader reads only individual Short package ZIPs already created by the existing Creator. It does not run FFmpeg, edit subtitles, repackage videos, or modify the existing creation workflow.
