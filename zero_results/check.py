"""Can people find the words they see in a PDF? python3 check.py FILE.pdf ..."""
import os, re, subprocess, sys, tempfile, unicodedata, pathlib, json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from ctypes import byref, c_int
from io import BytesIO
from math import ceil, floor

import pikepdf
from PIL import ImageDraw
import pypdfium2 as pdfium

from .pdf import _classify_fonts, _extraction_source, _font_aliases, _page_words

SCAN_KINDS = ('scan', 'scan read as English', 'picture of Hindi')
DEVANAGARI = re.compile(r"[\u0900-\u097f\ua8e0-\ua8ff\U00011b00-\U00011b5f]")
HINDI = re.compile(r"^[\u0904-\u0939\u0958-\u0961][\u0900-\u0963]{2,}$")

def norm(s):
    s = unicodedata.normalize("NFD", s)
    return re.sub(r"[\s\u200b-\u200d\u00ad]", "", s)

def _ocr_tsv(path, languages, options=()):
    command = ["tesseract", path, "-", "-l", languages, *options, "-c", "tessedit_create_tsv=1"]
    if data := os.environ.get("TESSDATA"):
        command.extend(["--tessdata-dir", data])
    out = subprocess.run(command, capture_output=True, text=True,
                         env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if "Failed loading language 'hin'" in out.stderr:
        raise RuntimeError("Hindi OCR data isn't installed")
    out.check_returncode()
    for line in out.stdout.splitlines()[1:]:
        c = line.split("\t")
        if len(c) == 12 and c[0] == "5":
            yield int(c[1]) - 1, c[11].strip("।,.;:()[]{}'\"“”‘’-–—/|"), float(c[10]), tuple(map(int, c[6:10]))


def ocr(image, folder, *, psm=None, languages="hin+eng"):
    path = pathlib.Path(folder) / "p.png"
    image.save(path)
    options = () if psm is None else ("--psm", str(psm))
    for _, word, conf, box in _ocr_tsv(path, languages, options):
        yield word, conf, box


def ocr_lines(images, folder):
    folder = pathlib.Path(folder)
    paths = []
    for i, image in enumerate(images):
        path = folder / f"line-{i}.png"
        image.save(path, dpi=(350, 350))
        paths.append(path)
    manifest = folder / "lines.txt"
    manifest.write_text("".join(f"{path}\n" for path in paths))
    return _ocr_tsv(manifest, "hin", ("--psm", "7"))


def pages_to_read(n): return sorted({0, n // 2, n - 1})

def read_page(job):
    i, small, large, folder = job; folder = pathlib.Path(folder) / str(i); folder.mkdir()
    low = {w for w, c, _ in ocr(small, folder) if c >= 60}
    # a word counts only if two readings at different sizes agree
    return i, [(w, c, box) for w, c, box in ocr(large, folder) if c >= 90 and w in low and HINDI.match(w)]

def poppler(path, i):
    return subprocess.run(["pdftotext", "-f", str(i + 1), "-l", str(i + 1), path, "-"], capture_output=True, text=True).stdout

def picture_boxes(page):
    """Locate image objects in page coordinates, including images inside forms."""
    transforms = [pdfium.PdfMatrix()]
    for obj in page.get_objects(max_depth=10):
        parent = transforms[obj.level]
        if obj.type == pdfium.raw.FPDF_PAGEOBJ_FORM:
            transforms[obj.level + 1:] = [obj.get_matrix().multiply(parent)]
        elif obj.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
            yield parent.on_rect(*obj.get_pos())


def mostly_picture(page, boxes):
    left, bottom, right, top = page.get_bbox()
    return any(max(0, min(x1, right) - max(x0, left))
               * max(0, min(y1, top) - max(y0, bottom))
               > .5 * (right - left) * (top - bottom)
               for x0, y0, x1, y1 in boxes)


def device_box(page, size, box):
    points = []
    for x, y in zip(box[::2], box[1::2]):
        dx, dy = c_int(), c_int()
        if not pdfium.raw.FPDF_PageToDevice(page, 0, 0, *size, 0, x, y, byref(dx), byref(dy)):
            raise ValueError('Could not locate content on the page.')
        points.append((dx.value, dy.value))
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def inside_picture(box, pictures):
    left, top, right, bottom = box
    x, y = (left + right) / 2, (top + bottom) / 2
    return any(a <= x <= c and b <= y <= d for a, b, c, d in pictures)


def check(path):
    seen, stored, jobs = {}, {}, []
    pictures, full_images, readings = {}, {}, {}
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
                    boxes = list(picture_boxes(page))
                    full_images[i] = mostly_picture(page, boxes)
                    pictures[i] = [device_box(page, images[-1].size, box) for box in boxes]
                    jobs.append((i, *images, tmp))
        with ThreadPoolExecutor(int(os.environ.get("CHECK_WORKERS", "3"))) as pool:
            for i, words in pool.map(read_page, jobs):
                both = [norm(t) for t in stored[i]]
                readings[i] = [inside_picture((x, y, x + w, y + h), pictures[i])
                               for _, _, (x, y, w, h) in words]
                for w, c, box in words:
                    # missing means missing for both PDF readers: PDFium (inside Chrome) and Poppler
                    seen.setdefault(w, dict(page=i + 1, box=[round(v * 72 / 250, 1) for v in box], conf=round(c), found=any(norm(w) in t for t in both)))
    total = len(seen); missing = {w: v for w, v in seen.items() if not v["found"]}
    share = 1 - len(missing) / total if total else None; blank = all(len(t.strip()) < 20 for p in stored.values() for t in p)
    verdict = "too little Hindi read" if total < 8 else "no text at all" if blank else "fine" if share >= .9 else "partly broken" if share >= .5 else "broken"
    proof = max(missing, key=lambda w: (missing[w]["conf"] // 2, len(w)), default=None)
    return dict(file=pathlib.Path(path).name, pages=pages, words=total, found=total - len(missing), share=share, verdict=verdict, proof=proof and dict(word=proof, **missing[proof]), missing=list(missing)[:12],
                kind=check_kind(path, stored, verdict, full_images, readings))


def old_fonts(path, indices):
    with pikepdf.open(path) as structure, _extraction_source(structure, path) as source:
        aliases = _font_aliases(structure)
        with closing(pdfium.PdfDocument(source)) as document:
            words = [_page_words(document, i, aliases) for i in indices]
        fonts, _, _ = _classify_fonts(structure, aliases, words)
    return bool(fonts)


def check_kind(path, stored, verdict, full_images, readings):
    if verdict == 'fine':
        return None
    if old_fonts(path, stored):
        return 'old font'
    if any(DEVANAGARI.search(text) for pair in stored.values() for text in pair):
        return 'wrong letters' if verdict in ('broken', 'partly broken') else None
    if any(full_images[i] and any(len(re.findall(r'[A-Za-z]{2,}', t)) >= 3
                                   or len(re.findall(r'[A-Za-z]', t)) >= 20 for t in pair)
           for i, pair in stored.items()):
        return 'scan read as English'
    if any(full_images.values()):
        return 'scan'
    picture_words = [inside for page in readings.values() for inside in page]
    if picture_words and all(picture_words) and any(
            readings[i] and any(re.search(r'[A-Za-z]{2,}', t) for t in pair)
            for i, pair in stored.items()):
        return 'picture of Hindi'
    return None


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
