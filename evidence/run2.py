"""Takes the first 10 usable PDFs per office, as SAMPLE.md says. python3 run.py ; resumes from results.json"""
import csv,json,hashlib,pathlib,subprocess,sys,time,re
from concurrent.futures import ThreadPoolExecutor
H=pathlib.Path(__file__).parent; sys.path.insert(0,str(H.parent/"check")); from check import check
O=H/"results.json"; D=json.loads(O.read_text()) if O.exists() else {}; (H/"pdf").mkdir(exist_ok=True); seen={r["sha"] for r in D.values() if "sha" in r}
U={}
for x in csv.DictReader(open(H/"urls-2.csv",encoding="utf-8-sig")):
    if x["url"].startswith("http"): U.setdefault(x["tag"],[]).append(x["url"])
def office(t):
    n=sum(1 for r in D.values() if r["office"]==t and "verdict" in r and r["verdict"]!="too little Hindi read")
    for u in U[t]:
        if n>=10: break
        if u in D: continue
        f=H/"pdf"/(hashlib.sha1(u.encode()).hexdigest()[:10]+".pdf"); r=dict(office=t)
        c=subprocess.run(["curl","-skL","-m","45","--max-filesize","10000000","-A","Mozilla/5.0","-o",f,u]).returncode
        b=f.read_bytes() if f.exists() else b""
        if c==63: r["skip"]="over 10 MB"
        elif c or not b: r["skip"]=f"no download ({c})"
        elif b"%PDF" not in b[:1024]: r["skip"]="not a PDF"
        else:
            r["sha"]=hashlib.sha256(b).hexdigest()
            if r["sha"] in seen: r["skip"]="copy"
            else:
                seen.add(r["sha"]); s=time.time()
                try: r.update(check(str(f)),seconds=round(time.time()-s,1)); n+=r["verdict"]!="too little Hindi read"
                except Exception as e: r["skip"]="unreadable: "+type(e).__name__
        if "words" not in r and f.exists(): f.unlink()
        D[u]=r; O.write_text(json.dumps(D,ensure_ascii=False,indent=0)); print(t,n,r.get("skip") or (r["verdict"],r["found"],r["words"],r["proof"] and r["proof"]["word"]),flush=True); time.sleep(1)
with ThreadPoolExecutor(2) as p: list(p.map(office,U))
