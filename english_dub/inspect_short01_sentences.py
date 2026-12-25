import json,os,urllib.request
repo=os.environ["GITHUB_REPOSITORY"]; token=os.environ["GITHUB_TOKEN"]
owner,name=repo.split("/",1)
h={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","User-Agent":"sentence-inspector"}
req=urllib.request.Request(f"https://api.github.com/repos/{owner}/{name}/releases/tags/Friday",headers=h)
with urllib.request.urlopen(req) as r: rel=json.load(r)
a=next(x for x in rel["assets"] if x["name"]=="shorts_manifest.json")
h["Accept"]="application/octet-stream"
req=urllib.request.Request(a["url"],headers=h)
with urllib.request.urlopen(req) as r: manifest=json.loads(r.read().decode("utf-8-sig"))
clip=manifest["shorts"][0]
print("SHORT",clip.get("start_seconds"),clip.get("end_seconds"))
for i,c in enumerate(clip["subtitles"],1):
 print(f'{i:02d} [{c["start_seconds"]:.3f}-{c["end_seconds"]:.3f}] {c["text"]}')
