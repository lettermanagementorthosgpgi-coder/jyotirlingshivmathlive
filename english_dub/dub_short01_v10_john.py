# v10-john: human-reviewed English phrasing, fit by adapting wording—not slowing the voice.
import csv, json, os, pathlib, subprocess, urllib.request, urllib.parse, re

REPO=os.environ["GITHUB_REPOSITORY"]
TOKEN=os.environ["GITHUB_TOKEN"]
TAG=os.environ.get("RELEASE_TAG","Friday")
ROOT=pathlib.Path("work"); ROOT.mkdir(exist_ok=True)
API="https://api.github.com"

# Each pair corresponds to the two subtitle cues in one of the eight source thought groups.
# Candidate order: concise, standard, expanded. The selector chooses by measured Piper duration.
TRANSLATIONS=[
[
["Today, we discuss Bhagavad Gita, Chapter Four, Verse 33.",
 "Today, we are discussing Chapter Four, Verse 33 of the Bhagavad Gita.",
 "Today, we are here with you to discuss the thirty-third verse of Chapter Four of the Bhagavad Gita. Let us begin our discussion."],
["The verse teaches: the sacrifice of knowledge is superior to material sacrifice, O Arjuna.",
 "The verse says that the sacrifice of knowledge is superior to the sacrifice of material possessions, O Arjuna, the scorcher of enemies.",
 "O Arjuna, the sacrifice performed through knowledge is superior to a sacrifice made with material offerings."]
],
[
["All actions culminate in knowledge.",
 "All actions ultimately culminate in knowledge.",
 "The verse concludes that all actions, without exception, ultimately reach their culmination in knowledge. This is its central teaching."],
["This is today's verse. Let us understand its traditional meaning.",
 "This is today's verse. Let us first understand its traditional explanation.",
 "This is the verse for today. Let us begin by understanding its classical interpretation."]
],
[
["Some sacrifices require material substances and ritual actions.",
 "Certain sacrifices require material substances as well as ritual actions.",
 "There are many forms of sacrifice in which material substances and the performance of ritual actions are both required."],
["These are called dravyamaya yajnas—material-based sacrifices.",
 "All such sacrifices are called dravyamaya yajnas, or material-based sacrifices.",
 "Sacrifices in which material offerings predominate are known as dravyamaya yajnas."]
],
[
["In other words, a ritual or act of worship may involve offerings.",
 "In other words, a ritual or act of worship may involve material offerings.",
 "Put simply, a sacrifice or any act of worship may be performed using material offerings."],
["Such a sacrifice is called a dravyayajna.",
 "When material substances are used, we call it a dravyayajna.",
 "Whenever a sacrifice or act of worship uses material substances as offerings, that form of sacrifice is called a dravyayajna."]
],
[
["A sacrifice without material offerings is not a dravyayajna.",
 "If a sacrifice needs no material offerings, it cannot be called a dravyayajna.",
 "If a sacrifice is performed without requiring any material substance or offering, it cannot be placed in the category of a dravyayajna."],
["Is that clear?",
 "Is that clear now?",
 "We cannot call such a sacrifice a dravyayajna. Is the difference clear to you now? Have you understood this point?"]
],
[
["The suffix 'maya' after 'dravya' means predominance.",
 "The suffix 'maya' added to 'dravya' conveys abundance or predominance.",
 "The word 'dravya' is followed by the suffix 'maya', which here conveys abundance or predominance, meaning that this substance is present in the greatest measure."],
["A pot made chiefly of clay is called mrinmaya.",
 "A vessel made predominantly of clay is called mrinmaya, or clay-made.",
 "For example, a vessel in which clay is the principal or predominant material is called mrinmaya, meaning made primarily of clay."]
],
[
["A sacrifice dominated by material offerings is dravyamaya.",
 "Likewise, a sacrifice in which material offerings predominate is called dravyamaya.",
 "In the same way, a sacrifice made predominantly with material substances is called a dravyamaya yajna."],
["The sacrifice of knowledge is superior.",
 "The sacrifice of knowledge is superior because it needs no material offerings or ritual action.",
 "That is why the sacrifice of knowledge is superior: it does not depend on material substances or ritual actions."]
],
[
["A dravyayajna requires material offerings.",
 "A material sacrifice requires material offerings.",
 "In a dravyayajna, material substances or offerings are required. Such a sacrifice depends on the use of material things."],
["A jnanayajna needs neither materials nor even ritual action.",
 "A sacrifice of knowledge needs no material substances—not even ritual action.",
 "By contrast, a jnanayajna requires no material offerings; according to this explanation, it does not even require ritual action."]
]
]

def request(url,data=None,headers=None,method=None,timeout=300):
    h={"Authorization":f"Bearer {TOKEN}","Accept":"application/vnd.github+json",
       "X-GitHub-Api-Version":"2022-11-28","User-Agent":"Jyotirling-English-Dub-v10-John"}
    if headers: h.update(headers)
    req=urllib.request.Request(url,data=data,headers=h,method=method)
    with urllib.request.urlopen(req,timeout=timeout) as r: return r.read()

def download_release_asset(name,dest):
    owner,repo=REPO.split("/",1)
    rel=json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    asset=next((a for a in rel.get("assets",[]) if a["name"]==name),None)
    if not asset: raise RuntimeError(f"Release {TAG!r} में {name} नहीं मिली।")
    data=request(asset["url"],headers={"Accept":"application/octet-stream"})
    pathlib.Path(dest).write_bytes(data)
    print(f"Downloaded {name}: {len(data)} bytes",flush=True)

def run(cmd):
    print("+"," ".join(map(str,cmd)),flush=True)
    subprocess.run(list(map(str,cmd)),check=True)

def duration(path):
    out=subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=noprint_wrappers=1:nokey=1",str(path)],text=True)
    return float(out.strip())

def srt_time(sec):
    ms=max(0,round(sec*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def speech_intervals(audio):
    p=subprocess.run(["ffmpeg","-hide_banner","-i",str(audio),"-af",
        "silencedetect=noise=-32dB:d=0.22","-f","null","-"],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,check=False)
    total=duration(audio); intervals=[]; cursor=0.0; in_silence=False
    for m in re.finditer(r"silence_start:\s*([0-9.]+)|silence_end:\s*([0-9.]+)",p.stderr):
        if m.group(1) is not None:
            s=float(m.group(1))
            if s-cursor>=0.12: intervals.append((cursor,s))
            in_silence=True
        else:
            cursor=float(m.group(2)); in_silence=False
    if not in_silence and total-cursor>=0.12: intervals.append((cursor,total))
    print(f"Detected {len(intervals)} active Hindi speech intervals.",flush=True)
    return intervals

def make_tts(text,path,voice):
    run(["python","-m","piper","-m",str(voice),"-f",str(path),"--",text])

def choose_candidate(candidates,slot,index,voice):
    trials=[]
    for j,text in enumerate(candidates):
        wav=ROOT/f"cue-{index:02}-candidate-{j}.wav"
        make_tts(text,wav,voice)
        sec=duration(wav); ratio=sec/max(slot,.25)
        trials.append((ratio,sec,text,wav))
    fitting=[x for x in trials if x[0] <= 1.20]
    if not fitting:
        best=min(trials,key=lambda x:x[0])
        raise RuntimeError(
            f"Cue {index} cannot fit even its concise English version at natural speed: "
            f"{best[1]:.2f}s voice for {slot:.2f}s Hindi speech window. Shorten wording before release.")
    # Prefer the candidate closest to the speaker's measured active speaking time.
    # Never slow down the voice; natural Piper speed is retained.
    return min(fitting,key=lambda x:abs(1.0-x[0]))

def main():
    work=ROOT
    download_release_asset("source.mp4",work/"source.mp4")
    download_release_asset("shorts_manifest.json",work/"shorts_manifest.json")
    manifest=json.loads((work/"shorts_manifest.json").read_text(encoding="utf-8-sig"))
    shorts=manifest.get("shorts")
    if not isinstance(shorts,list) or not shorts: raise RuntimeError('JSON में "shorts" list नहीं मिली।')
    clip=shorts[0]; start=float(clip["start_seconds"]); end=float(clip["end_seconds"]); clip_duration=end-start
    if not (0<clip_duration<=180): raise RuntimeError("Short 01 duration invalid.")
    cues=clip.get("subtitles")
    if not isinstance(cues,list) or len(cues)!=16:
        raise RuntimeError(f"v10-john expects 16 subtitle cues for Short 01; found {len(cues) if isinstance(cues,list) else 0}. No guessed alignment was made.")

    # Reproduce the v8 thought-group boundaries, then check that they match the reviewed translation map.
    groups=[]; current=[]
    for cue in cues:
        if not str(cue.get("text","")).strip(): continue
        cs,ce=float(cue["start_seconds"]),float(cue["end_seconds"])
        if current:
            gap=cs-float(current[-1]["end_seconds"])
            span=ce-float(current[0]["start_seconds"])
            if gap>1.10 or span>18.0:
                groups.append(current); current=[]
        current.append(cue)
    if current: groups.append(current)
    if len(groups)!=8 or any(len(g)!=2 for g in groups):
        raise RuntimeError("Short 01 subtitle grouping changed; reviewed cue-to-translation map needs human remapping.")

    audio=work/"source-speech-detect.wav"
    run(["ffmpeg","-y","-loglevel","error","-ss",start,"-i",work/"source.mp4",
         "-t",clip_duration,"-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",audio])
    intervals=speech_intervals(audio)
    run(["python","-m","piper.download_voices","--data-dir",str(work/"voices"),"en_US-john-medium"])
    voice=work/"voices/en_US-john-medium.onnx"
    if not voice.exists(): raise RuntimeError("Piper English voice model not found.")

    selected=[]; review=[]
    for gi,group in enumerate(groups):
        for ci,cue in enumerate(group):
            idx=gi*2+ci+1
            cs=float(cue["start_seconds"]); ce=float(cue["end_seconds"])
            overlaps=[(max(a,cs),min(b,ce)) for a,b in intervals if b>cs and a<ce]
            if overlaps:
                active_start=overlaps[0][0]; active_end=overlaps[-1][1]
            else:
                active_start,active_end=cs,ce
            slot=max(.25,active_end-active_start)
            ratio,spoken,text,wav=choose_candidate(TRANSLATIONS[gi][ci],slot,idx,voice)
            selected.append((wav,round(active_start*1000),spoken,slot))
            review.append({
                "cue":idx,"group":gi+1,"hindi_source":str(cue.get("text","")),
                "english_selected":text,"active_start":round(active_start,3),
                "active_end":round(active_end,3),"hindi_active_seconds":round(slot,3),
                "english_voice_seconds":round(spoken,3),"voice_to_hindi_time_ratio":round(ratio,3),
                "timing_note":"natural voice; wording selected for this window"
            })
            print(f"Cue {idx}: Hindi window {slot:.2f}s; English {spoken:.2f}s; ratio {ratio:.2f}",flush=True)

    # Keep the original picture; English narration is placed only inside the corresponding Hindi cue windows.
    silent=work/"picture.mp4"
    run(["ffmpeg","-y","-ss",start,"-i",work/"source.mp4","-t",clip_duration,
         "-an","-vf","scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
         "-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p",
         "-movflags","+faststart",silent])
    inputs=[]; filters=[]
    for i,(wav,delay,spoken,slot) in enumerate(selected):
        inputs += ["-i",wav]
        filters.append(f"[{i}:a]adelay={delay}|{delay},volume=1.0[a{i}]")
    labels="".join(f"[a{i}]" for i in range(len(selected)))
    filters.append(f"{labels}amix=inputs={len(selected)}:duration=longest:normalize=0,"
                   f"apad,atrim=duration={clip_duration:.3f}[mix]")
    mix=work/"english-voice.wav"
    run(["ffmpeg","-y","-loglevel","error",*inputs,"-filter_complex",";".join(filters),
         "-map","[mix]","-ac","2","-ar","44100",mix])
    output=pathlib.Path("eng-short-01-v10-john.mp4")
    run(["ffmpeg","-y","-i",silent,"-i",mix,"-map","0:v:0","-map","1:a:0",
         "-c:v","copy","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",output])
    if duration(output)<clip_duration-1.0: raise RuntimeError("Output MP4 duration unexpectedly short.")

    review_path=work/"eng-short-01-v10-john-review.csv"
    with review_path.open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(review[0].keys())); w.writeheader(); w.writerows(review)
    owner,repo=REPO.split("/",1)
    rel=json.loads(request(f"{API}/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(TAG)}"))
    for path,ctype in [(output,"video/mp4"),(review_path,"text/csv")]:
        if any(a["name"]==path.name for a in rel.get("assets",[])):
            raise RuntimeError(f"Release already contains {path.name}; will not overwrite.")
        url=rel["upload_url"].split("{",1)[0]+"?name="+urllib.parse.quote(path.name)
        request(url,data=path.read_bytes(),headers={"Content-Type":ctype,"Accept":"application/vnd.github+json"},
                method="POST",timeout=600)
        print(f"Uploaded {path.name}",flush=True)
    print("SUCCESS: v10-john completed. No subtitles were burned into the video; no artificial voice slowing was used.",flush=True)
    for row in review: print(f"EN {row['cue']}: {row['english_selected']}",flush=True)

if __name__=="__main__": main()
