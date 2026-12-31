"""Can people find the words they see in a PDF? python3 check.py FILE.pdf ..."""
import os, re, subprocess, sys, tempfile, unicodedata, pathlib, json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from io import BytesIO
from math import ceil, floor

import pikepdf
from PIL import ImageDraw
import pypdfium2 as pdfium

from .pdf import _classify_fonts, _extraction_source, _font_aliases, _page_words

HINDI = re.compile(r"^[\u0904-\u0939\u0958-\u0961][\u0900-\u0963]{2,}$")

def norm(s):
    s = unicodedata.normalize("NFD", s)
    return re.sub(r"[\s\u200b-\u200d\u00ad]", "", s)

def ocr(image, folder):
    p = pathlib.Path(folder) / "p.png"; image.save(p)
    command = ["tesseract", p, "-", "-l", "hin+eng", "-c", "tessedit_create_tsv=1"]
    if data := os.environ.get("TESSDATA"):
        command.extend(["--tessdata-dir", data])
    out = subprocess.run(command, capture_output=True, text=True,
                         env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if "Failed loading language 'hin'" in out.stderr:
        raise RuntimeError("Hindi OCR data isn't installed")
    out.check_returncode()
    for line in out.stdout.splitlines()[1:]:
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
    seen, stored, jobs = {}, {}, []
    with tempfile.TemporaryDirectory() as tmp:
        with open_document(path) as doc:
            pages = len(doc)
            for i in pages_to_read(pages):
                with closing(doc[i]) as page, closing(page.get_textpage()) as page_text:
                    stored[i] = (page_text.get_text_bounded(), poppler(path, i))
                    images = []
                    for dpi in (150, 250):
                        with closing(page.render(scale=dpi / 72, grayscale=True)) as bitmap:
                            images.append(bitmap.to_pil().copy())
                    jobs.append((i, *images, tmp))
        with ThreadPoolExecutor(int(os.environ.get("CHECK_WORKERS", "3"))) as pool:
            for i, words in pool.map(read_page, jobs):
                both = [norm(t) for t in stored[i]]
                for w, c, box in words:
                    # missing means missing for both PDF readers: PDFium (inside Chrome) and Poppler
                    seen.setdefault(w, dict(page=i + 1, box=[round(v * 72 / 250, 1) for v in box], conf=round(c), found=any(norm(w) in t for t in both)))
    total = len(seen); missing = {w: v for w, v in seen.items() if not v["found"]}
    share = 1 - len(missing) / total if total else None; blank = all(len(t.strip()) < 20 for p in stored.values() for t in p)
    verdict = "too little Hindi read" if total < 8 else "no text at all" if blank else "fine" if share >= .9 else "partly broken" if share >= .5 else "broken"
    proof = max(missing, key=lambda w: (missing[w]["conf"] // 2, len(w)), default=None)
    return dict(file=pathlib.Path(path).name, pages=pages, words=total, found=total - len(missing), share=share, verdict=verdict, proof=proof and dict(word=proof, **missing[proof]), missing=list(missing)[:12],
                kind=check_kind(path, stored, verdict))

def check_kind(path, stored, verdict):
    with pikepdf.open(path) as structure, _extraction_source(structure, path) as source:
        aliases = _font_aliases(structure)
        with closing(pdfium.PdfDocument(source)) as document:
            words = [_page_words(document, i, aliases) for i in stored]
        fonts, _, _ = _classify_fonts(structure, aliases, words)
    if fonts:
        return 'old font'
    if not any(re.search(r"[\u0900-\u097f\ua8e0-\ua8ff\U00011b00-\U00011b5f]", text)
               for pair in stored.values() for text in pair):
        return 'scan'
    return 'wrong letters' if verdict in ('broken', 'partly broken') else None


@contextmanager
def open_document(path):
    try:
        # A file that is only copy-protected, or slightly damaged, still opens in a browser, so it is checked too.
        with pikepdf.open(path) as document:
            if not len(document.pages):
                raise ValueError("This PDF has no pages.")
        with closing(pdfium.PdfDocument(str(path))) as document:
            yield document
    except pikepdf.PasswordError as exc:
        raise ValueError("This PDF needs a password. Upload an unlocked copy.") from exc
    except (pikepdf.PdfError, pdfium.PdfiumError) as exc:
        raise ValueError("This file is not a readable PDF.") from exc


def crop(path, proof):
    scale = 200 / 72
    x, y, width, height = proof["box"]
    with (
        open_document(path) as doc,
        closing(doc[proof["page"] - 1]) as page,
        closing(page.render(scale=scale)) as bitmap,
    ):
        image = bitmap.to_pil()
        left = max(0, floor((x - 48) * scale))
        top = max(0, floor((y - 8) * scale))
        right = min(image.width, ceil((x + width + 48) * scale))
        bottom = min(image.height, ceil((y + height + 8) * scale))
        excerpt = image.crop((left, top, right, bottom)).convert("RGB")
    ImageDraw.Draw(excerpt).rectangle(
        (x * scale - left - 1, y * scale - top - 1,
         (x + width) * scale - left + 1, (y + height) * scale - top + 1),
        outline="#00685c", width=2,
    )
    buffer = BytesIO()
    excerpt.save(buffer, format="PNG")
    return buffer.getvalue()


def proof_found(path, proof):
    i = proof["page"] - 1
    with (
        closing(pdfium.PdfDocument(str(path))) as doc,
        closing(doc[i]) as page,
        closing(page.get_textpage()) as page_text,
    ):
        return any(norm(proof["word"]) in norm(text) for text in
                   (page_text.get_text_bounded(), poppler(path, i)))


if __name__ == "__main__":
    for f in sys.argv[1:]: print(json.dumps(check(f), ensure_ascii=False))
