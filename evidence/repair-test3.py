"""Third repair test (MARKS.md): 100 random changes from three unseen files, laid out for reading by eye."""
import json,sys,random,pathlib,warnings; warnings.filterwarnings("ignore")
sys.path.insert(0,"repo"); import pypdfium2 as P; from zero_results.respell import respell
from PIL import Image,ImageDraw
import tempfile; S=tempfile.gettempdir()+'/'; out=pathlib.Path("repair-test3-out"); out.mkdir(exist_ok=True); C=[]
from concurrent.futures import ProcessPoolExecutor as X
def go(f): r=respell("sample/pdf/"+f,out/f,force=True); return f,r
if __name__=="__main__":
    with X(3) as p:
        for f,r in p.map(go,json.load(open("repair-test3-files.json"))):
            print(f,"pages",r["pages"],"replaced",r["words_replaced"],"unsure",r["words_kept_unsure"],"pixels",sum(r["pixels_differing"]),"lost",r["lost"]); C+=[(f,c) for c in r["changes"] if any("\u0900"<=k<="\u097f" for k in c["after"])]
    random.seed(2027); K=random.sample(C,100); json.dump(K,open("repair-test3-100.json","w"),ensure_ascii=False,indent=0)
    # Draw labels with a browser so that Hindi joins correctly
    import base64,io; h='<meta charset=utf-8><style>body{margin:0;font:19px "Kohinoor Devanagari"}div{display:inline-flex;width:296px;height:46px;border:1px solid #ccc;box-sizing:border-box;align-items:center;gap:6px;overflow:hidden}img{max-width:120px;max-height:40px}small{font:11px Arial;width:20px}i{font-style:normal;color:#a00;font-size:13px}</style>'
    for j,(f,c) in enumerate(K):
        g=P.PdfDocument("sample/pdf/"+f)[c["page"]-1]; H=g.get_height(); s=3; im=g.render(scale=s,grayscale=True).to_pil(); x0,y0,x1,y1=c["box"]; q=im.crop((int((x0-2)*s),int((H-y1-2)*s),int((x1+2)*s),int((H-y0+2)*s))); b=io.BytesIO(); q.save(b,"PNG")
        h+=f'<div><small>{j+1}</small><img src="data:image/png;base64,{base64.b64encode(b.getvalue()).decode()}"><b style="font-weight:400">{c["after"]}</b><i>{c["before"][:14]}</i></div>'
    open(S+"t3.html","w").write(h)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p: b=p.chromium.launch(channel="chrome"); g=b.new_page(viewport={"width":1490,"height":900}); g.goto("file://"+S+"t3.html"); g.screenshot(path=S+"t3.png",full_page=True); b.close()
