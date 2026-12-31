"""Share of all clearly read words that search finds, before and after repair, for each repaired test file."""
import json,sys,glob,os,warnings; warnings.filterwarnings("ignore")
sys.path.insert(0,"repo"); from zero_results.check import check
from concurrent.futures import ProcessPoolExecutor as X
J=[(d,f) for d in("repair-test2-out","repair-test3-out") for f in sorted(os.listdir(d)) if f.endswith(".pdf")]
def go(j):
    d,f=j; o=[]
    src="sample/pdf/"+f
    if not os.path.exists(src): src="sample/pdf/"+json.load(open("repair-test2-files.json"))[f[:-4]]
    for p in(src,d+"/"+f): r=check(p); o+=[r["found"],r["words"],r["verdict"]]
    return [d,f]+o
if __name__=="__main__":
    with X(3) as p: R=list(p.map(go,J))
    json.dump(R,open("repair-share.json","w"),indent=0)
    for r in R: print(*r)
