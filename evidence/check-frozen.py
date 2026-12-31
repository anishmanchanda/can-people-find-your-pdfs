"""Can people find the words they see in a PDF? python3 check.py FILE.pdf ..."""
import os, re, subprocess, sys, tempfile, unicodedata, pathlib, json
from concurrent.futures import ThreadPoolExecutor
import pypdfium2 as pdfium
DATA = os.environ.get("TESSDATA", str(pathlib.Path(__file__).resolve().parents[2] / "hack-mas/tessdata"))
HINDI = re.compile(r"^[\u0904-\u0939\u0958-\u0961][\u0900-\u0963]{2,}$")

def norm(s):
    s = unicodedata.normalize("NFD", s)
    return re.sub(r"[\s\u200b-\u200d\u00ad]", "", s)

def ocr(image, folder):
    p = pathlib.Path(folder) / "p.png"; image.save(p)
    out = subprocess.run(["tesseract", p, "-", "-l", "hin+eng", "--tessdata-dir", DATA, "-c", "tessedit_create_tsv=1"],
                         capture_output=True, text=True, check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
    for line in out.splitlines()[1:]:
        c = line.split("\t")
        if len(c) == 12 and c[0] == "5": yield c[11].strip("।,.;:()[]{}'\"“”‘’-–—/|"), float(c[10]), tuple(map(int, c[6:10]))

def pages_to_read(n): return sorted({0, n // 2, n - 1})

def read_page(job):
    i, small, large, folder = job; folder = pathlib.Path(folder) / str(i); folder.mkdir()
    low = {w for w, c, _ in ocr(small, folder) if c >= 60}
    # a word counts only if two readings at different sizes agree
    return i, [(w, c, box) for w, c, box in ocr(large, folder) if c >= 90 and w in low and HINDI.match(w)]

def poppler(path, i):
    return subprocess.run(["pdftotext", "-f", str(i + 1), "-l", str(i + 1), path, "-"], capture_output=True, text=True).stdout

def check(path):
    doc = pdfium.PdfDocument(str(path)); seen, stored, jobs = {}, {}, []
    with tempfile.TemporaryDirectory() as tmp:
        for i in pages_to_read(len(doc)):
            page = doc[i]; stored[i] = (page.get_textpage().get_text_bounded(), poppler(path, i))
            jobs.append((i, *(page.render(scale=d / 72, grayscale=True).to_pil() for d in (150, 250)), tmp))
        with ThreadPoolExecutor(3) as pool:
            for i, words in pool.map(read_page, jobs):
                both = [norm(t) for t in stored[i]]
                for w, c, box in words:
                    # missing means missing for both PDF readers: PDFium (inside Chrome) and Poppler
                    seen.setdefault(w, dict(page=i + 1, box=[round(v * 72 / 250, 1) for v in box], conf=round(c), found=any(norm(w) in t for t in both)))
    total = len(seen); missing = {w: v for w, v in seen.items() if not v["found"]}
    share = 1 - len(missing) / total if total else None; blank = all(len(t.strip()) < 20 for p in stored.values() for t in p)
    verdict = "too little Hindi read" if total < 8 else "no text at all" if blank else "fine" if share >= .9 else "partly broken" if share >= .5 else "broken"
    proof = max(missing, key=lambda w: (missing[w]["conf"] // 2, len(w)), default=None)
    return dict(file=pathlib.Path(path).name, pages=len(doc), words=total, found=total - len(missing), share=share, verdict=verdict, proof=proof and dict(word=proof, **missing[proof]), missing=list(missing)[:12])

if __name__ == "__main__":
    for f in sys.argv[1:]: print(json.dumps(check(f), ensure_ascii=False))
