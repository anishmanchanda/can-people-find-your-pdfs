"""The marks in repo/MARKS.md, judged from outside the tool. Written by Claude, not by Codex. python3 bench.py [before|after|ocr|pixels ...]"""
import ctypes, json, pathlib, subprocess, sys, tempfile, unicodedata, concurrent.futures as cf
import numpy as np, pypdfium2 as pdfium, pypdfium2.raw as raw
H=pathlib.Path(__file__).parent; SET="unseen" if "--unseen" in sys.argv else "third" if "--third" in sys.argv else "fourth" if "--fourth" in sys.argv else "words"; SRC={"words":"test-pdfs","fourth":"fourth"}.get(SET,"holdout"); OUT={"unseen":"out-unseen","third":"out-third","fourth":"out-fourth"}.get(SET,"out"); (H/OUT).mkdir(exist_ok=True); sys.argv=[a for a in sys.argv if a[:2]!="--"]; W=json.loads((H/f"words/{SET}.json").read_text()); nfc=lambda s:unicodedata.normalize("NFC",s)
def poppler(pdf,page): return nfc(subprocess.run(["pdftotext","-f",str(page),"-l",str(page),str(pdf),"-"],capture_output=True).stdout.decode("utf8","ignore"))
def chrome(pdf,page,words):  # PDFium's own search, what Ctrl+F in Chrome calls
    d=pdfium.PdfDocument(pdf); t=d[page-1].get_textpage(); got=[]
    for w in words:
        s=t.search(w); got.append(s.get_next() is not None)
    return got
def judge(path):
    r={}
    for k,v in W.items():
        p=path(k)
        if not p.exists(): r[k]={"missing":True,"poppler":[False]*len(v["words"]),"chrome":[False]*len(v["words"])}; continue
        t=poppler(p,v["page"]); r[k]={"poppler":[w in t for w in v["words"]],"chrome":chrome(p,v["page"],v["words"])}
    return r
def ocr(k):
    v=W[k]
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm","-r","300","-f",str(v["page"]),"-l",str(v["page"]),"-gray","-singlefile","-png",H/SRC/v["file"],d+"/p"],check=True)
        t=nfc(subprocess.run(["tesseract",d+"/p.png","-","-l","hin","--tessdata-dir",H/"tessdata"],capture_output=True).stdout.decode("utf8","ignore"))
    (H/OUT/f"ocr-{k}.txt").write_text(t); return k,[w in t for w in v["words"]]
def draw(pdf,i,how):
    if how=="pdfium": return np.asarray(pdfium.PdfDocument(pdf)[i].render(scale=150/72).to_pil().convert("RGB"),np.int16)
    b=subprocess.run(["pdftoppm","-r","150","-f",str(i+1),"-l",str(i+1),str(pdf)],capture_output=True).stdout; w,h=map(int,b.split(b"\n",3)[1].split()); return np.frombuffer(b[-w*h*3:],np.uint8).reshape(h,w,3).astype(np.int16)
def pixels(k):
    a,b=H/SRC/W[k]["file"],H/OUT/f"{k}.pdf"
    if not b.exists(): return k,"missing"
    n=len(pdfium.PdfDocument(a)); s=range(n) if n<=25 else sorted({*range(12),W[k]["page"]-1,*range(12,n,max(1,n//12))}); bad={}
    for how in("pdfium","poppler"): bad[how]=int(sum((draw(a,i,how)!=draw(b,i,how)).any(-1).sum() for i in s))
    return k,{**bad,"pages_checked":len(s),"pages":n}
what=sys.argv[1:] or ["before","after","ocr","pixels"]; F=H/OUT/"bench.json"; R=json.loads(F.read_text()) if F.exists() else {}
if "before" in what: R["before"]=judge(lambda k:H/SRC/W[k]["file"])
if "after" in what: R["after"]=judge(lambda k:H/OUT/f"{k}.pdf")
with cf.ThreadPoolExecutor(3) as ex:
    if "ocr" in what: R["ocr"]=dict(ex.map(ocr,W))
if "pixels" in what: R["pixels"]=dict(map(pixels,W))
F.write_text(json.dumps(R,ensure_ascii=False)); N=sum(len(v["words"]) for v in W.values())
for s in("before","after"):
    if s in R:
        for how in("poppler","chrome"): print(f"{s:7}{how:8}",sum(sum(x[how]) for x in R[s].values()),"of",N,{k:sum(x[how]) for k,x in R[s].items()})
        if s=="after": print("  missed:",{k:[w for w,a,b in zip(W[k]["words"],x["poppler"],x["chrome"]) if not(a and b)] for k,x in R[s].items()})
if "ocr" in R: print("plain OCR     ",sum(map(sum,R["ocr"].values())),"of",N,{k:sum(x) for k,x in R["ocr"].items()})
if "pixels" in R: print("pixels",R["pixels"])
