import json,sys,collections,warnings; warnings.filterwarnings("ignore")
sys.path.insert(0,"repo-web"); from zero_results.check import check
from concurrent.futures import ProcessPoolExecutor as P
def k(x):
    try: r=check("sample/pdf/"+x[1]); return x[0],x[1],r["verdict"],r["kind"]
    except Exception as e: return x[0],x[1],"error",str(e)
if __name__=="__main__":
    J=[(r["office"],r["file"]) for r in json.load(open("sample/results.json")).values() if r.get("verdict") and r["verdict"]!="too little Hindi read"]
    with P(2) as p: K=list(p.map(k,J))
    json.dump(K,open("kinds.json","w"),ensure_ascii=False,indent=0); print(collections.Counter((v,) + (kk,) for _,_,v,kk in K)); print(collections.Counter(kk for *_,kk in K))
