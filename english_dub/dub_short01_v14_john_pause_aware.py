import csv, json, os, pathlib, subprocess, urllib.request, urllib.parse, re
REPO=os.environ["GITHUB_REPOSITORY"]; TOKEN=os.environ["GITHUB_TOKEN"]
TAG=os.environ.get("RELEASE_TAG","Friday"); ROOT=pathlib.Path("work"); ROOT.mkdir(exist_ok=True)
API="https://api.github.com"
TRANSLATIONS=[
["We are here with you to discuss Chapter Four, Verse 33 of the Bhagavad Gita. Let us begin.",
"Today, we are here with you to discuss the thirty-third verse of Chapter Four of the Bhagavad Gita. Let us begin our discussion.",
"We are here with you today to discuss the thirty-third verse of Chapter Four of the Bhagavad Gita, and to understand the wisdom it offers. Let us begin."],
["The sacrifice of knowledge is superior to the sacrifice of material offerings, O Arjuna. All actions culminate in knowledge. This is today's verse; let us understand its traditional explanation.",
"The sacrifice of knowledge is superior to the sacrifice of material possessions, O Arjuna. All actions, in their entirety, culminate in knowledge. This is the verse we are discussing today. Let us first understand its classical explanation.",
"O Arjuna, the sacrifice performed through knowledge is superior to a sacrifice made with material offerings. Indeed, all actions ultimately find their culmination in knowledge. This is our verse for today, and let us now explore its traditional meaning."],
["Let us first understand the classical explanation. Sacrifices that require material substances and ritual actions are called dravyamaya yajnas.",
"Let us first understand the classical explanation. Those sacrifices in which material substances and ritual actions are required are known as dravyamaya yajnas, or material-based sacrifices.",
"Before going further, let us understand the traditional explanation. There are certain forms of sacrifice in which both material substances and the performance of ritual actions are required. Such sacrifices are called dravyamaya yajnas."],
["In other words, whenever a sacrifice or any such act requires material substances or offerings, it is called a dravyayajna. If a sacrifice requires no material offering at all, it cannot be called a dravyayajna. Is that clear?",
"In other words, whatever the form of sacrifice or ritual may be, if it requires material substances or offerings, we call it a dravyayajna. But if there is a sacrifice in which no material offering is required, then we cannot call it a dravyayajna. Is that clear now?",
"To put it simply, any sacrifice or ritual in which material substances are used as offerings is known as a dravyayajna. On the other hand, if a particular sacrifice does not require any material substance whatsoever, it cannot be placed in the category of a dravyayajna. I hope the distinction is clear."],
["The suffix 'maya' added to 'dravya' conveys abundance or predominance. A vessel made chiefly of clay is called mrinmaya. In the same way, a sacrifice dominated by material offerings is called dravyamaya. The sacrifice of knowledge is superior because it does not require material substances or ritual action.",
"The suffix 'maya' added to the word 'dravya' conveys the sense of abundance or predominance. For example, a vessel made predominantly of clay is called mrinmaya. In the same way, a sacrifice in which material offerings predominate is called dravyamaya. The sacrifice of knowledge is superior, because it does not require material substances or ritual actions.",
"When the suffix 'maya' is added to the word 'dravya', it conveys abundance or predominance. For example, a vessel whose principal material is clay is called mrinmaya. Likewise, a sacrifice in which material substances predominate is known as dravyamaya. The sacrifice of knowledge is superior to such a material sacrifice, because a jnanayajna does not depend on material offerings or ritual actions."],
["A dravyayajna requires material offerings. A jnanayajna, by contrast, does not require material substances; it does not even require ritual action.",
"In a dravyayajna, material substances or offerings are required. By contrast, a jnanayajna does not require material offerings, and it does not even depend on ritual action.",
"A material sacrifice, or dravyayajna, depends on material substances and offerings. A sacrifice of knowledge, however, requires no such material offerings; according to this explanation, it does not even depend upon ritual action."]
]

def request(url,headers=None):
    h={"Authorization":f"Bearer {TOKEN}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"Jyotirling-English-Dub-v12"}
    if headers: h.update(headers)
    with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=300) as r: return r.read()

def download_asset(name,dest):
    owner,repo=REPO.split("/",1)
    rel=json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    asset=next((a for a in rel.get("assets",[]) if a["name"]==name),None)
    if not asset: raise RuntimeError(f"Release {TAG!r} में {name} नहीं मिली।")
    data=request(asset["url"],headers={"Accept":"application/octet-stream"})
    pathlib.Path(dest).write_bytes(data)
    print(f"Downloaded {name}: {len(data)} bytes",flush=True)

def run(cmd):
    print("+"," ".join(map(str,cmd)),flush=True); subprocess.run(list(map(str,cmd)),check=True)

def duration(path):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],text=True).strip())

def speech_intervals(audio):
    p=subprocess.run(["ffmpeg","-hide_banner","-i",str(audio),"-af","silencedetect=noise=-32dB:d=0.22","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,check=False)
    total=duration(audio); raw=[]; cursor=0.0; in_silence=False
    for m in re.finditer(r"silence_start:\s*([0-9.]+)|silence_end:\s*([0-9.]+)",p.stderr):
        if m.group(1) is not None:
            s=float(m.group(1))
            if s-cursor>=0.16: raw.append((cursor,s))
            in_silence=True
        else: cursor=float(m.group(2)); in_silence=False
    if not in_silence and total-cursor>=0.16: raw.append((cursor,total))
    merged=[]
    for a,b in raw:
        if merged and a-merged[-1][1]<0.42: merged[-1]=(merged[-1][0],b)
        else: merged.append((a,b))
    return merged

def ov(a,b,c,d): return max(0.0,min(b,d)-max(a,c))

def main():
    download_asset("source.mp4",ROOT/"source.mp4"); download_asset("shorts_manifest.json",ROOT/"shorts_manifest.json")
    manifest=json.loads((ROOT/"shorts_manifest.json").read_text(encoding="utf-8-sig"))
    clip=manifest["shorts"][0]; start=float(clip["start_seconds"]); end=float(clip["end_seconds"]); clipdur=end-start
    cues=clip.get("subtitles",[])
    if len(cues)!=16: raise RuntimeError(f"Expected 16 subtitle cues; found {len(cues)}.")
    ranges=[(0,0),(1,2),(3,5),(6,9),(10,13),(14,15)]
    groups=[[cues[i] for i in range(a,b+1)] for a,b in ranges]
    audio=ROOT/"source-speech-detect.wav"
    run(["ffmpeg","-y","-loglevel","error","-ss",start,"-i",ROOT/"source.mp4","-t",clipdur,"-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",audio])
    intervals=speech_intervals(audio)
    # Subtitle cues may be source-video absolute or clip-relative. Select the offset with best acoustic overlap.
    options=[]
    for offset in (0.0,-start):
        score=sum(ov(a,b,float(c["start_seconds"])+offset,float(c["end_seconds"])+offset) for g in groups for c in g for a,b in intervals)
        options.append((score,offset))
    score,offset=max(options)
    print(f"Subtitle timestamp offset: {offset:.3f}s; overlap score {score:.2f}",flush=True)
    run(["python","-m","piper.download_voices","--data-dir",str(ROOT/"voices"),"en_US-john-medium"])
    voice=ROOT/"voices/en_US-john-medium.onnx"
    if not voice.exists(): raise RuntimeError("Piper John voice model missing.")

    selected=[]; review=[]
    for gi,g in enumerate(groups):
        cue_start=max(0.0,float(g[0]["start_seconds"])+offset)
        cue_end=min(clipdur,float(g[-1]["end_seconds"])+offset)
        slots=[(max(a,cue_start),min(b,cue_end)) for a,b in intervals if b>cue_start and a<cue_end and min(b,cue_end)-max(a,cue_start)>=0.30]
        if not slots: raise RuntimeError(f"Group {gi+1}: no detected Hindi speech windows.")
        # Merge across the shortest pauses if the detector produced too many tiny windows.
        max_chunks=max(2,min(14,len(TRANSLATIONS[gi][2].split())//3))
        while len(slots)>max_chunks:
            gaps=[(slots[i+1][0]-slots[i][1],i) for i in range(len(slots)-1)]
            _,i=min(gaps)
            slots[i:i+2]=[(slots[i][0],slots[i+1][1])]
        active=sum(b-a for a,b in slots)
        if active<=0: raise RuntimeError(f"Group {gi+1}: invalid active speech duration.")
        best=None
        for ci,candidate in enumerate(TRANSLATIONS[gi]):
            words=candidate.split()
            if len(words)<len(slots)*2: continue
            weights=[b-a for a,b in slots]; remw=len(words); remt=sum(weights); pos=0; chunks=[]
            for si,w in enumerate(weights):
                if si==len(weights)-1: n=remw
                else:
                    n=max(2,round(remw*w/remt))
                    n=min(n,remw-2*(len(weights)-si-1))
                chunk=" ".join(words[pos:pos+n])
                if si<len(weights)-1 and chunk[-1] not in ",;:!? .": chunk+=","
                chunks.append(chunk); pos+=n; remw-=n; remt-=w
            wavs=[]; secs=[]; valid=True
            for si,(chunk,(a,b)) in enumerate(zip(chunks,slots)):
                wav=ROOT/f"v14-group-{gi+1:02}-window-{si+1:02}-candidate-{ci}.wav"
                run(["python","-m","piper","-m",str(voice),"-f",wav,"--",chunk])
                sec=duration(wav); avail=b-a
                print(f"  candidate {ci+1} window {si+1}: Hindi {a:.2f}-{b:.2f}s ({avail:.2f}s), English {sec:.2f}s",flush=True)
                if sec>avail*1.20: valid=False
                wavs.append((wav,round(a*1000))); secs.append(sec)
            if valid:
                score_candidate=abs(active-sum(secs))
                if best is None or score_candidate<best[0]: best=(score_candidate,candidate,chunks,wavs,secs,ci)
        if best is None:
            print(f"FAILED GROUP {gi+1} detected windows: " + " | ".join(f"{a:.2f}-{b:.2f}s ({b-a:.2f}s)" for a,b in slots), flush=True)
            raise RuntimeError(f"Group {gi+1}: no natural-speed candidate fits. Window-by-window durations are printed above for diagnosis; no audio was slowed.")
        _,text,chunks,wavs,secs,ci=best
        selected.extend(wavs)
        hindi=" ".join(str(c.get("text","")).strip() for c in g)
        timing=" | ".join(f"{a:.2f}-{b:.2f}s: {chunk} ({sec:.2f}s)" for (a,b),chunk,sec in zip(slots,chunks,secs))
        review.append({"sentence_group":gi+1,"source_cues":f"{ranges[gi][0]+1}-{ranges[gi][1]+1}","hindi_source_full_group":hindi,"english_translation":text,"hindi_active_seconds":round(active,3),"speech_windows":len(slots),"john_window_timing":timing,"timing_note":"John voice at natural speed; English chunks are placed in detected Hindi speech windows; no publishing."})
        print(f"Group {gi+1}: {len(slots)} windows; Hindi active {active:.2f}s; John voice {sum(secs):.2f}s; candidate {ci+1}",flush=True)

    silent=ROOT/"picture.mp4"
    run(["ffmpeg","-y","-ss",start,"-i",ROOT/"source.mp4","-t",clipdur,"-an","-vf","scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-movflags","+faststart",silent])
    inputs=[]; filters=[]
    for i,(wav,delay) in enumerate(selected):
        inputs += ["-i",wav]; filters.append(f"[{i}:a]adelay={delay}|{delay},volume=1.0[a{i}]")
    labels="".join(f"[a{i}]" for i in range(len(selected)))
    filters.append(f"{labels}amix=inputs={len(selected)}:duration=longest:normalize=0,apad,atrim=duration={clipdur:.3f}[mix]")
    mix=ROOT/"english-voice.wav"
    run(["ffmpeg","-y","-loglevel","error",*inputs,"-filter_complex",";".join(filters),"-map","[mix]","-ac","2","-ar","44100",mix])
    output=pathlib.Path("eng-short-01-v14-john-window-sync.mp4")
    run(["ffmpeg","-y","-i",silent,"-i",mix,"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",output])
    if duration(output)<clipdur-1.0: raise RuntimeError("Output MP4 duration unexpectedly short.")
    with (ROOT/"eng-short-01-v14-john-window-sync-review.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(review[0].keys())); w.writeheader(); w.writerows(review)
    print("SUCCESS: v14 John speech-window sync test completed. Review only; no release upload or publication.",flush=True)
    for row in review: print(f"EN {row['sentence_group']}: {row['english_translation']}",flush=True)

if __name__=="__main__": main()
