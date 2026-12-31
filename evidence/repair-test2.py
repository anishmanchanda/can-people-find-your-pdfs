"""TESSDATA=... repo-test/.venv/bin/python repair-test.py : MARKS.md, repair of wrongly spelt files. Words were written by eye first."""
import json,sys,subprocess,pathlib,time,warnings; warnings.filterwarnings("ignore")
sys.path.insert(0,"repo"); import pypdfium2 as P
from zero_results.respell import respell; from zero_results.pdf import repair; from zero_results.check import norm
F=json.load(open("repair-test2-files.json")); W=json.load(open("repair-test2-words.json")); out=pathlib.Path("repair-test2-out"); out.mkdir(exist_ok=True); R={}
def texts(f):
    d=P.PdfDocument(str(f)); return [norm(d[0].get_textpage().get_text_bounded()),norm(subprocess.run(["pdftotext","-l","1",f,"-"],capture_output=True,text=True).stdout)]
for o in (sys.argv[1:] or F):
    f="sample/pdf/"+F[o]; g=out/(o+".pdf"); t=time.time()
    try: r=repair(f,g,force=True) if o=="up" else respell(f,g,force=True)
    except Exception as e: print(o,"FAILED",type(e).__name__,e,flush=True); json.dump({"error":str(e)},open(out/(o+".json"),"w")); continue
    a,b=texts(f),texts(g); before=[w for w in W[o] if any(norm(w) in x for x in a)]; after=[w for w in W[o] if any(norm(w) in x for x in b)]; both=[w for w in W[o] if all(norm(w) in x for x in b)]
    json.dump(dict(before=before,after=after,after_both_readers=both,pixels=sum(r["pixels_differing"]),pages=r["pages"],replaced=r.get("words_replaced",r.get("words_repaired")),unsure=r.get("words_kept_unsure"),lost=r.get("lost"),seconds=round(time.time()-t),changes=r.get("changes")),open(out/(o+".json"),"w"),ensure_ascii=False)
    print(o,"before",len(before),"after",len(after),"both readers",len(both),"missing",[w for w in W[o] if w not in after],"pixels",sum(r["pixels_differing"]),"pages",r["pages"],round(time.time()-t),"s",flush=True)
