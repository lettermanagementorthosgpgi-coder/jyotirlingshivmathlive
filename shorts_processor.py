import io, json, os, re, subprocess, zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from googleapiclient.http import MediaIoBaseDownload

OUT=Path("shorts_output")
def run(cmd, timeout=1800):
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
    if p.returncode: raise RuntimeError((p.stderr or p.stdout)[-3000:])
def youtube():
    from live_scheduler import get_youtube_service
    return get_youtube_service()
def stamp(s):
    h,m,tail=s.strip().replace(",",".").split(":")
    sec,ms=(tail.split(".")+["0"])[:2]
    return int(h)*3600+int(m)*60+int(sec)+int((ms+"000")[:3])/1000
def parse_srt(src):
    rows=[]
    for block in re.split(r"\n\s*\n",src.strip()):
        ls=[x.strip() for x in block.splitlines() if x.strip()]
        t=next((x for x in ls if "-->" in x),None)
        if not t: continue
        try: a,b=[x.strip().split()[0] for x in t.split("-->")]
        except Exception: continue
        i=ls.index(t); text=re.sub(r"<[^>]+>",""," ".join(ls[i+1:])).strip()
        if text: rows.append({"start":stamp(a),"end":stamp(b),"text":text})
    return rows
def transcribe(video_id):
    audio="shorts_audio.%(ext)s"
    run(["yt-dlp","--no-playlist","-f","bestaudio/best","-x","--audio-format","mp3","-o",audio,f"https://www.youtube.com/watch?v={video_id}"])
    source=Path("shorts_audio.mp3")
    if not source.exists(): raise RuntimeError("Audio file नहीं मिली।")
    run(["ffmpeg","-y","-i",str(source),"-f","segment","-segment_time","480","-c","copy","shorts_audio_%03d.mp3"])
    key=os.environ.get("OPENAI_API_KEY")
    if not key: raise RuntimeError("Captions नहीं मिले और Whisper API key अनुपलब्ध है।")
    outputs=[]
    for index,path in enumerate(sorted(Path(".").glob("shorts_audio_[0-9][0-9][0-9].mp3"))):
        boundary="----JSMShortsBoundary"; data=path.read_bytes()
        body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-1\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\nhi\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\nsrt\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n").encode()+data+f"\r\n--{boundary}--\r\n".encode()
        req=Request("https://api.openai.com/v1/audio/transcriptions",data=body,headers={"Authorization":f"Bearer {key}","Content-Type":f"multipart/form-data; boundary={boundary}"})
        with urlopen(req,timeout=900) as response: part=response.read().decode("utf-8","replace")
        offset=index*480
        for block in re.split(r"\n\s*\n",part.strip()):
            lines=block.splitlines()
            if len(lines)<3 or "-->" not in lines[1]: continue
            left,right=[x.strip() for x in lines[1].split("-->")]
            def shift(v):
                h,m,t=v.replace(",",".").split(":"); sec,ms=(t.split(".")+["0"])[:2]
                total=int(h)*3600+int(m)*60+int(sec)+int((ms+"000")[:3])/1000+offset
                hh=int(total//3600); mm=int((total%3600)//60); ss=total%60
                return f"{hh:02}:{mm:02}:{ss:06.3f}".replace(".",",")
            outputs.extend([str(len(outputs)+1),f"{shift(left)} --> {shift(right)}"," ".join(lines[2:]),""])
    return "\n".join(outputs)
def captions(api,vid):
    try:
        tracks=api.captions().list(part="snippet",videoId=vid).execute().get("items",[])
        tracks=[x for x in tracks if x.get("snippet",{}).get("language") in ("hi","hi-IN")]
        if not tracks: return None
        req=api.captions().download(id=tracks[0]["id"],tfmt="srt")
        buf=io.BytesIO(); dl=MediaIoBaseDownload(buf,req); done=False
        while not done: _,done=dl.next_chunk()
        return buf.getvalue().decode("utf-8-sig","replace")
    except Exception as e:
        print("YouTube captions download unavailable; trying Whisper:",e)
        return None
def ai(prompt):
    cf,acct=os.getenv("CLOUDFLARE_API_TOKEN"),os.getenv("CLOUDFLARE_ACCOUNT_ID")
    if cf and acct:
        try:
            model=os.getenv("CLOUDFLARE_TEXT_MODEL","@cf/openai/gpt-oss-120b")
            u=f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
            p={"messages":[{"role":"user","content":prompt}],"max_tokens":3000}
            q=Request(u,data=json.dumps(p,ensure_ascii=False).encode(),headers={"Authorization":f"Bearer {cf}","Content-Type":"application/json"})
            with urlopen(q,timeout=180) as r: d=json.loads(r.read())
            z=d.get("result",d); return z.get("response") or z.get("text"),"Cloudflare"
        except Exception as e: print("Cloudflare fallback:",e)
    key=os.getenv("OPENAI_API_KEY")
    if key:
        try:
            p={"model":os.getenv("OPENAI_TEXT_MODEL","gpt-4o-mini"),"messages":[{"role":"user","content":prompt}],"response_format":{"type":"json_object"}}
            q=Request("https://api.openai.com/v1/chat/completions",data=json.dumps(p,ensure_ascii=False).encode(),headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"})
            with urlopen(q,timeout=180) as r: d=json.loads(r.read())
            return d["choices"][0]["message"]["content"],"OpenAI"
        except Exception as e: print("GPT fallback:",e)
    key=os.getenv("GEMINI_API_KEY")
    if key:
        model=os.getenv("GEMINI_TEXT_MODEL","gemini-2.5-flash")
        u=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        p={"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json","maxOutputTokens":3000}}
        q=Request(u,data=json.dumps(p,ensure_ascii=False).encode(),headers={"Content-Type":"application/json"})
        with urlopen(q,timeout=180) as r: d=json.loads(r.read())
        return d["candidates"][0]["content"]["parts"][0]["text"],"Gemini"
    raise RuntimeError("कोई configured AI provider उपलब्ध नहीं है।")
def main():
    vid=os.getenv("SHORTS_VIDEO_ID","").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}",vid): raise RuntimeError("11-अक्षरों वाला YouTube Video ID भरें।")
    count=int(os.getenv("SHORTS_COUNT","5")); low=int(os.getenv("SHORTS_MIN_SECONDS","10")); high=int(os.getenv("SHORTS_MAX_SECONDS","60"))
    if not 1<=count<=10 or not 5<=low<high<=60: raise RuntimeError("Shorts count 1-10 तथा समय 5-60 सेकंड रखें।")
    api=youtube()
    info=api.videos().list(part="snippet",id=vid).execute().get("items",[])
    if not info: raise RuntimeError("Video ID नहीं मिला या इस OAuth खाते को access नहीं है।")
    title=info[0]["snippet"].get("title","YouTube video")
    raw=captions(api,vid)
    if not raw: print("YouTube captions नहीं मिले; Whisper fallback शुरू।"); raw=transcribe(vid)
    seg=parse_srt(raw)
    if not seg: raise RuntimeError("कोई timestamped caption/transcript नहीं मिला।")
    transcript=[{"i":i,"start":round(x["start"],2),"end":round(x["end"],2),"text":x["text"]} for i,x in enumerate(seg)]
    prompt=f"""Hindi transcript proofread करें: अर्थ न बदलें, संदिग्ध शब्द न गढ़ें। {count} अलग-अलग Shorts चुनें; प्रत्येक {low}-{high} सेकंड का हो और पूरा विचार/वाक्य हो, वाक्य के बीच न कटे। उपलब्ध समय सीमा से बाहर न जाएँ। हर clip के लिए caption_cues भी दें; cues के start/end clip के आरंभ से relative seconds हों। केवल JSON लौटाएँ: {{"clips":[{{"start":0,"end":20,"title":"...","caption_text":"पूरा सुधारा वाक्य","caption_cues":[{{"start":0,"end":3,"text":"पहला भाग"}}],"description":"..."}}]}}. Transcript: {json.dumps(transcript,ensure_ascii=False)}"""
    text,provider=ai(prompt)
    text=re.sub("^"+chr(96)*3+r"(?:json)?\s*|\s*"+chr(96)*3+"$","",text.strip(),flags=re.I)
    clips=json.loads(text).get("clips",[])
    good=[]
    for c in clips:
        try:
            a,b=float(c["start"]),float(c["end"])
            if low<=b-a<=high and 0<=a< b <=seg[-1]["end"]+1 and c.get("caption_text"): good.append(c)
        except Exception: pass
        if len(good)>=count: break
    if not good: raise RuntimeError("AI ने निर्धारित अवधि में कोई valid complete-thought clip नहीं चुना।")
    video="shorts_source.mp4"
    run(["yt-dlp","--no-playlist","-f","bv*+ba/b","--merge-output-format","mp4","-o",video,f"https://www.youtube.com/watch?v={vid}"])
    if not Path(video).exists(): raise RuntimeError("मूल वीडियो डाउनलोड नहीं हुआ।")
    OUT.mkdir(exist_ok=True); manifest={"video_id":vid,"video_title":title,"ai_provider":provider,"shorts":[]}
    def ts(v):
        n=int(v*1000); h,n=divmod(n,3600000); m,n=divmod(n,60000); s,n=divmod(n,1000); return f"{h:02}:{m:02}:{s:02},{n:03}"
    for i,c in enumerate(good,1):
        a,b=float(c["start"]),float(c["end"]); base=OUT/f"short_{i:02d}"
        # Require timed caption cues so subtitles stay synchronized with speech.
        srt=base.with_suffix(".srt")
        cues=c.get("caption_cues") or []
        valid_cues=[]
        for cue in cues:
            try:
                ca,cb=float(cue["start"]),float(cue["end"])
                line=re.sub(r"\s+"," ",str(cue["text"])).strip()
                if line and 0 <= ca < cb <= (b-a)+0.5:
                    valid_cues.append((ca,cb,line))
            except Exception:
                continue
        if not valid_cues:
            raise RuntimeError("AI ने समय-सिंक किए हुए Hindi caption cues नहीं दिए; सुरक्षित रूप से रुक गए।")
        srt_text=[]
        for n,(ca,cb,line) in enumerate(valid_cues,1):
            srt_text.extend([str(n),f"{ts(ca)} --> {ts(cb)}",line,""])
        srt.write_text("\n".join(srt_text),encoding="utf-8")
        mp4=base.with_suffix(".mp4")
        vf=("split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:12[blur];"
            "[fg]scale=1080:608:force_original_aspect_ratio=decrease[main];[blur][main]overlay=(W-w)/2:(H-h)/2,"
            f"subtitles={srt.as_posix()}:force_style='FontName=Noto Sans Devanagari,FontSize=18,Outline=2,Shadow=1,Alignment=2,MarginV=170'")
        run(["ffmpeg","-y","-ss",str(a),"-i",video,"-t",str(b-a),"-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","21","-c:a","aac","-movflags","+faststart",str(mp4)])
        manifest["shorts"].append({"file":mp4.name,"srt":srt.name,"start":a,"end":b,"title":c.get("title",""),"description":c.get("description",""),"caption_text":c["caption_text"]})
    (OUT/"metadata.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    with zipfile.ZipFile("youtube_shorts_package.zip","w",zipfile.ZIP_DEFLATED) as z:
        for p in OUT.iterdir(): z.write(p,p.name)
    print(f"तैयार: {len(good)} Shorts; youtube_shorts_package.zip")
if __name__=="__main__": main()
