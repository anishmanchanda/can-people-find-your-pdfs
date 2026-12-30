"""Blind check: where the repaired text and plain OCR disagree on a page, show the printed word and both readings without saying whose is whose.
python3 versus.py make -> out-fourth/versus/{sheet*.png,key.json}; then write judged.txt (one line: number A|B|both|neither); python3 versus.py score"""
import base64, io, json, pathlib, random, re, subprocess, sys, tempfile, unicodedata, difflib
from PIL import Image
H=pathlib.Path(__file__).parent; W=json.loads((H/"words/fourth.json").read_text()); D=H/"out-fourth/versus"; D.mkdir(parents=True,exist_ok=True)
clean=lambda s:re.sub(r"^[^\u0900-\u097f]+|[^\u0900-\u097f]+$","",unicodedata.normalize("NFC",s).replace("\u200d","").replace("\u200c","").strip("।॥॰ः"))
def toks(s): return [w for w in (clean(x) for x in re.split(r"[\s/\-–—(),.:;।|]+",s)) if len(w)>1]
if sys.argv[1]=="make":
    rows=[]; stats={}
    for k,v in W.items():
        p=H/"out-fourth"/f"{k}.pdf"
        if not p.exists(): stats[k]="not repaired"; continue
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftoppm","-r","300","-f",str(v["page"]),"-l",str(v["page"]),"-gray","-singlefile","-png",p,d+"/p"],check=True)
            tsv=subprocess.run(["tesseract",d+"/p.png","-","-l","hin+eng","--tessdata-dir",H/"tessdata","-c","tessedit_create_tsv=1"],capture_output=True,text=True).stdout; img=Image.open(d+"/p.png").convert("L").copy()
        ocr=[]
        for r in tsv.splitlines()[1:]:
            c=r.split("\t")
            if len(c)==12 and c[11].strip(): ocr+=[(t,tuple(map(int,c[6:10]))) for t in toks(c[11])]
        ours=toks(subprocess.run(["pdftotext","-f",str(v["page"]),"-l",str(v["page"]),p,"-"],capture_output=True,text=True).stdout)
        a=[t for t,_ in ocr]; m=difflib.SequenceMatcher(None,ours,a,autojunk=False); same=0; extra=0
        for op,i,j,x,y in m.get_opcodes():
            if op=="equal": same+=j-i
            elif op=="replace" and j-i==y-x:
                for n in range(j-i): rows.append((k,ours[i+n],a[x+n],img.crop((ocr[x+n][1][0]-12,ocr[x+n][1][1]-14,ocr[x+n][1][0]+ocr[x+n][1][2]+12,ocr[x+n][1][1]+ocr[x+n][1][3]+14))))
            else: extra+=max(j-i,y-x)
        stats[k]={"ours":len(ours),"ocr":len(a),"same":same,"not_aligned":extra}
    random.seed(4); random.shuffle(rows); key=[]; cells=""
    for n,(k,o,t,c) in enumerate(rows,1):
        swap=random.random()<.5; A,B=(t,o) if swap else (o,t); key.append({"n":n,"file":k,"ours":"B" if swap else "A","A":A,"B":B}); f=io.BytesIO(); c.save(f,"PNG")
        cells+=f'<div><b>{n}</b><img src="data:image/png;base64,{base64.b64encode(f.getvalue()).decode()}"><p>A {A}<br>B {B}</p></div>'
    (D/"sheet.html").write_text('<meta charset=utf-8><style>body{margin:8px;width:1500px;display:grid;grid-template-columns:1fr 1fr 1fr;font:26px/1.45 "Kohinoor Devanagari"}div{display:flex;gap:12px;align-items:center;border-bottom:1px solid #aaa;height:92px}img{max-height:70px;max-width:210px}p{margin:0}b{font-size:17px;width:26px}</style>'+cells)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p: b=p.chromium.launch(channel="chrome"); g=b.new_page(viewport={"width":1520,"height":800}); g.goto((D/"sheet.html").as_uri()); g.screenshot(path=D/"sheet.png",full_page=True); b.close()
    (D/"key.json").write_text(json.dumps({"stats":stats,"key":key},ensure_ascii=False,indent=1)); print(json.dumps(stats,indent=0)); print(len(rows),"to judge")
else:
    K=json.loads((D/"key.json").read_text()); J=dict(l.split()[:2] for l in (D/"judged.txt").read_text().splitlines() if l.strip()); r={"ours":0,"ocr":0,"both":0,"neither":0}
    for q in K["key"]:
        j=J[str(q["n"])]; r[j if j in("both","neither") else "ours" if j==q["ours"] else "ocr"]+=1
    print(r,"| same on both:",sum(s["same"] for s in K["stats"].values() if isinstance(s,dict)),"| not aligned:",sum(s["not_aligned"] for s in K["stats"].values() if isinstance(s,dict)))
