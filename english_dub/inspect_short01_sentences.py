import json,os,urllib.request
repo=os.environ["GITHUB_REPOSITORY"]; token=os.environ["GITHUB_TOKEN"]
owner,name=repo.split("/",1)
h={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","User-Agent":"sentence-inspector"}
req=urllib.request.Request(f"https://api.github.com/repos/{owner}/{name}/releases/tags/Friday",headers=h)
with urllib.request.urlopen(req) as r: rel=json.load(r)
a=next(x for x in rel["assets"] if x["name"]=="shorts_manifest.sbv")
h["Accept"]="application/octet-stream"
req=urllib.request.Request(a["url"],headers=h)
with urllib.request.urlopen(req) as r: raw=r.read().decode("utf-8-sig")
print("SBV SIZE",len(raw))
print(raw)
