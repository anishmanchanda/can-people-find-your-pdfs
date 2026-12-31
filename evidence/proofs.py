"""Search each failing file for its example word in three readers. Writes sample/proofs.csv. Run from the ventureforge folder."""
import csv,json,re,subprocess,unicodedata as U,warnings; warnings.filterwarnings("ignore")
import pypdfium2 as P
n=lambda s:re.sub(r"\s+","",U.normalize("NFC",s).replace("\u200c","").replace("\u200d",""))
urls={}
for f in("sample/urls.csv","sample/urls-2.csv"):
    for r in csv.reader(open(f)): 
        for u in r:
            if u.startswith("http"): urls[u]=1
R=[(k,r) for k,r in json.load(open("sample/results.json")).items() if r.get("proof") and r["verdict"] in ("broken","partly broken","no text at all")]
pairs="\n".join(f"sample/pdf/{r['file']}\t{r['proof']['word']}" for _,r in R)
A={l.split("\t")[0]:l.split("\t")[-1] for l in subprocess.run(["swift","check/apple.swift"],input=pairs,capture_output=True,text=True).stdout.splitlines()}
w=csv.writer(open("sample/proofs.csv","w")); w.writerow("office source sha256 page word chrome_pdfium poppler apple".split()); T=[0,0,0]
for k,r in R:
    f="sample/pdf/"+r["file"]; x=n(r["proof"]["word"]); d=P.PdfDocument(f)
    a=sum(n(p.get_textpage().get_text_bounded()).count(x) for p in d); b=n(subprocess.run(["pdftotext",f,"-"],capture_output=True,text=True).stdout).count(x); c=int(A.get(f,-9))
    w.writerow([r["office"],k if k.startswith("http") else r.get("url",""),r["sha"],r["proof"]["page"],r["proof"]["word"],a,b,c]); T=[T[0]+(a>0),T[1]+(b>0),T[2]+(c!=0)]
print(len(R),"files; found by PDFium, Poppler, Apple:",T)
