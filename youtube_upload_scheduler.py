import json, os, io, zipfile, tempfile, urllib.request, urllib.error
from datetime import datetime, timezone
from pathlib import Path
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

API="https://api.github.com"
REPO=os.environ["GH_REPOSITORY"]
TOKEN=os.environ["GH_TOKEN"]
QUEUE_PATH="upload_queue/queue.json"
SCOPE=["https://www.googleapis.com/auth/youtube.upload"]

def gh(path, method="GET", data=None):
    req=urllib.request.Request(API+path, data=(json.dumps(data).encode() if data is not None else None), method=method,
      headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"Jyotirling-Shorts-Uploader"})
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            raw=r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        if e.code==404:return None
        raise RuntimeError(f"GitHub API {e.code}: {e.read().decode(errors='replace')[:1000]}")

def save_queue(obj, sha):
    body={"message":"Update YouTube upload queue status","content":__import__("base64").b64encode(json.dumps(obj,ensure_ascii=False,indent=2).encode()).decode(),"branch":"main"}
    if sha: body["sha"]=sha
    gh("/repos/"+REPO+"/contents/"+QUEUE_PATH,"PUT",body)

def youtube_client():
    required=["YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN"]
    missing=[x for x in required if not os.getenv(x)]
    if missing: raise RuntimeError("GitHub Secrets missing: "+", ".join(missing))
    creds=Credentials(None,refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
      token_uri="https://oauth2.googleapis.com/token",client_id=os.environ["YOUTUBE_CLIENT_ID"],
      client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],scopes=SCOPE)
    return build("youtube","v3",credentials=creds,cache_discovery=False)

def download_asset(item):
    release=gh(f"/repos/{REPO}/releases/tags/{item['release_tag']}")
    if not release: raise RuntimeError("Release not found: "+item["release_tag"])
    asset=next((a for a in release.get("assets",[]) if int(a["id"])==int(item["asset_id"])),None)
    if not asset: raise RuntimeError("Release asset missing: "+str(item["asset_name"]))
    req=urllib.request.Request(asset["url"],headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/octet-stream","User-Agent":"Jyotirling-Shorts-Uploader"})
    with urllib.request.urlopen(req,timeout=300) as r: raw=r.read()
    z=zipfile.ZipFile(io.BytesIO(raw))
    mp4=next((n for n in z.namelist() if n.lower().endswith(".mp4")),None)
    meta=next((n for n in z.namelist() if n.lower().endswith("_metadata.json")),None)
    if not mp4 or not meta: raise RuntimeError("Package must contain MP4 and *_metadata.json")
    return z.read(mp4),json.loads(z.read(meta).decode("utf-8"))

def main():
    path="/repos/"+REPO+"/contents/"+QUEUE_PATH
    current=gh(path)
    if not current: print("No upload queue yet."); return
    import base64
    obj=json.loads(base64.b64decode(current["content"]).decode("utf-8"))
    entries=obj.get("queue",[])
    now=datetime.now(timezone.utc)
    # Upload every selected pending item now, then let YouTube publish it at its chosen future time.
    # This avoids depending on GitHub cron precision for the actual public release moment.
    due=[x for x in entries if x.get("status")=="pending"]
    if not due: print("No pending uploads."); return
    yt=youtube_client()
    for item in sorted(due,key=lambda x:x["scheduled_at"]):
      # Persist an in-progress marker before the upload to reduce accidental duplicates on reruns.
      item["status"]="uploading"
      latest=gh(path)
      save_queue(obj,latest["sha"] if latest else current["sha"])
      try:
        video_bytes,meta=download_asset(item)
        scheduled=datetime.fromisoformat(item["scheduled_at"].replace("Z","+00:00"))
        # YouTube requires a private video with publishAt for future scheduling.
        future=(scheduled-now).total_seconds()>120
        status={"privacyStatus":"private" if future else "public"}
        if future: status["publishAt"]=scheduled.isoformat().replace("+00:00","Z")
        description=str(meta.get("description",""))
        hashtags=meta.get("hashtags",[])
        if hashtags:
          hashtag_line=" ".join(str(x) for x in hashtags)
          if hashtag_line not in description:
            description=(description+"\\n\\n"+hashtag_line).strip()
        tags=[]
        used=0
        for tag in meta.get("tags",[]):
          value=str(tag).strip()
          if value and used+len(value)+(1 if tags else 0)<=500:
            tags.append(value); used+=len(value)+(1 if len(tags)>1 else 0)
        snippet={"title":str(meta.get("title","Jyotirling Shivmath"))[:100],
          "description":description[:5000],
          "tags":tags,
          "categoryId":"22"}
        request=yt.videos().insert(part="snippet,status",body={"snippet":snippet,"status":status},
          media_body=MediaIoBaseUpload(io.BytesIO(video_bytes),mimetype="video/mp4",resumable=True))
        response=None
        while response is None:
          _,response=request.next_chunk()
        item["status"]="scheduled" if future else "published"
        item["youtube_video_id"]=response.get("id")
        item["youtube_url"]="https://www.youtube.com/watch?v="+response.get("id","")
        item["processed_at"]=datetime.now(timezone.utc).isoformat()
        item["message"]="YouTube scheduled; it will become Public at the selected time." if future else "Uploaded Public."
        print(item["message"],item.get("asset_name"),item.get("youtube_url"))
      except Exception as exc:
        item["status"]="error"; item["error"]=str(exc)[:1500]
        print("UPLOAD ERROR",item.get("asset_name"),str(exc))
      # Persist each final state before processing the next independent Short.
      latest=gh(path)
      obj["queue"]=entries
      save_queue(obj,latest["sha"] if latest else current["sha"])

if __name__=="__main__": main()
