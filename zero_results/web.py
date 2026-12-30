"""Local web interface for the Zero Results repair engine."""
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing, suppress
from ctypes import byref, c_int
from dataclasses import dataclass
from io import BytesIO
import json
import os
from math import ceil
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
import unicodedata
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import pikepdf
import pypdfium2 as pdfium
from pypdfium2 import raw
from PIL import ImageChops

from .pdf import SignedPDFError, _read_page, _union, repair


STATIC = Path(__file__).with_name('static')
MAX_BYTES = 40_000_000
HOSTED = os.environ.get('RENDER_EXTERNAL_HOSTNAME')  # set by the free host of the public demo
MAX_PAGES = 40 if HOSTED else 400  # the free host has little memory
MAX_JOBS = 20
LIFETIME = 900 if HOSTED else 3600
NO_LEGACY = "This file's text is already fine, or it's a scan. Nothing was changed."


@dataclass
class Job:
    folder: Path
    expires: float
    state: str = 'uploading'
    message: str = 'Uploading PDF…'
    report: dict | None = None
    task: asyncio.Task | None = None

    @property
    def original(self):
        return self.folder / 'original.pdf'

    @property
    def repaired(self):
        return self.folder / 'repaired.pdf'


def repair_job(job, force):
    try:
        with pikepdf.open(job.original) as document:
            pages = len(document.pages)
        if not pages:
            return 'error', 'This PDF has no pages.', None
        if pages > MAX_PAGES:
            return 'error', f'Choose a PDF with {MAX_PAGES} pages or fewer.', None
        report = repair(job.original, job.repaired, force=force)
    except SignedPDFError:
        return 'signed', 'Repairing this PDF invalidates its digital signature.', None
    except pikepdf.PasswordError:
        return 'error', 'This PDF needs a password. Upload an unlocked copy.', None
    except (pikepdf.PdfError, pdfium.PdfiumError):
        return 'error', 'This file is not a readable PDF.', None
    except (ValueError, OSError):
        return 'error', 'This PDF could not be repaired.', None
    if not report['fonts_repaired']:
        return 'clean', NO_LEGACY, None
    if not job.repaired.exists():
        return 'error', 'The page pictures differed. Nothing was changed.', report
    return 'ready', 'Repair complete.', report


def dimensions(page):
    return tuple(ceil(size * 110 / 72) for size in page.get_size())


def device_box(page, box):
    width, height = dimensions(page)
    points = []
    for x in box[::2]:
        for y in box[1::2]:
            dx, dy = c_int(), c_int()
            raw.FPDF_PageToDevice(page, 0, 0, width, height, 0, x, y, byref(dx), byref(dy))
            points.append((dx.value, dy.value))
    xs, ys = zip(*points)
    return [min(xs)/width, min(ys)/height, max(xs)/width, max(ys)/height]


@asynccontextmanager
async def lifespan(app):
    with TemporaryDirectory(prefix='zero-results-') as folder, ThreadPoolExecutor(max_workers=1) as worker:
        app.state.folder = Path(folder)
        app.state.worker = worker
        app.state.jobs = {}

        async def expire():
            while True:
                await asyncio.sleep(5)
                for key, job in list(app.state.jobs.items()):
                    if job.expires <= monotonic() and job.state not in ('uploading', 'working'):
                        del app.state.jobs[key]
                        await run_pdf(app, shutil.rmtree, job.folder, True)

        cleanup = asyncio.create_task(expire())
        try:
            yield
        finally:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup
            await asyncio.gather(*(job.task for job in app.state.jobs.values() if job.task))


async def run_pdf(app, function, *args):
    # PDFium calls, including those inside the engine, must never overlap.
    return await asyncio.get_running_loop().run_in_executor(app.state.worker, function, *args)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'] + [HOSTED] * bool(HOSTED))
app.mount('/static', StaticFiles(directory=STATIC), name='static')


@app.middleware('http')
async def local_responses(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/')
def index():
    return FileResponse(STATIC / 'index.html')


@app.get('/api/sample')
def sample_available():
    return {'available': (STATIC / 'sample.pdf').is_file(), 'hosted': bool(HOSTED), 'max_pages': MAX_PAGES}


def new_job(app):
    key = uuid4().hex
    folder = app.state.folder / key
    folder.mkdir()
    job = Job(folder, monotonic() + LIFETIME)
    app.state.jobs[key] = job
    return key, job


def start(app, job, force=False):
    job.state, job.message = 'working', 'Checking the PDF, repairing text, and comparing page pictures…'

    async def work():
        try:
            job.state, job.message, job.report = await run_pdf(app, repair_job, job, force)
        except Exception:
            job.state, job.message = 'error', 'This PDF could not be repaired.'

    job.task = asyncio.create_task(work())


@app.post('/api/upload', status_code=202)
async def upload(request: Request):
    if request.headers.get('content-type', '').split(';')[0].lower() not in (
        'application/pdf', 'application/octet-stream'
    ):
        raise HTTPException(415, 'Choose a PDF file.')
    declared = request.headers.get('content-length')
    if declared and declared.isdecimal() and int(declared) > MAX_BYTES:
        raise HTTPException(413, 'Choose a PDF no larger than 40 MB.')

    if len(request.app.state.jobs) >= MAX_JOBS:
        raise HTTPException(503, 'Too many files are open right now. Try again in a few minutes.')
    key, job = new_job(request.app)
    try:
        size = 0
        header = bytearray()
        with job.original.open('wb') as target:
            async for part in request.stream():
                size += len(part)
                if size > MAX_BYTES:
                    raise HTTPException(413, 'Choose a PDF no larger than 40 MB.')
                if len(header) < 1024:
                    header.extend(part[:1024 - len(header)])
                if len(header) == 1024 and b'%PDF-' not in header:
                    raise HTTPException(415, 'This file is not a PDF.')
                target.write(part)
        if b'%PDF-' not in header:
            raise HTTPException(415, 'This file is not a PDF.')
    except BaseException:
        del request.app.state.jobs[key]
        shutil.rmtree(job.folder)
        raise
    start(request.app, job)
    return {'id': key}


def get_job(request, key, state=None):
    job = request.app.state.jobs.get(key)
    if job is None or job.expires <= monotonic():
        raise HTTPException(404, 'This upload expired. Upload the PDF again.')
    if state and job.state != state:
        raise HTTPException(409, job.message)
    return job


@app.get('/api/jobs/{key}')
async def status(request: Request, key: str):
    job = get_job(request, key)
    review_pages = Counter()
    if job.state == 'ready':
        for field in ('doubtful_words', 'unrepaired_words'):
            review_pages.update(word['page'] for word in job.report[field])
    return {
        'review_pages': dict(sorted(review_pages.items())),
        'state': job.state, 'message': job.message,
        'pages': job.report['pages'] if job.report else 0,
        'pixels': sum(job.report['pixels_differing']) if job.report else None,
    }


@app.post('/api/jobs/{key}/force', status_code=202)
async def force(request: Request, key: str):
    start(request.app, get_job(request, key, 'signed'), force=True)
    return {'id': key}


def page_job(request, key, number):
    job = get_job(request, key, 'ready')
    if not 1 <= number <= job.report['pages']:
        raise HTTPException(404, 'Page not found.')
    return job


def png(image):
    buffer = BytesIO()
    image.save(buffer, format='PNG')
    return Response(buffer.getvalue(), media_type='image/png')


def render(path, number):
    with closing(pdfium.PdfDocument(path)) as document:
        document.init_forms()
        with closing(document[number - 1]) as page, closing(page.render(scale=110/72)) as bitmap:
            return bitmap.to_pil().convert('RGB')


def picture(job, number, side):
    if side == 'difference':
        return png(ImageChops.difference(render(job.original, number), render(job.repaired, number)))
    return png(render(job.original if side == 'original' else job.repaired, number))


@app.get('/api/jobs/{key}/pages/{number}/image/{side}')
async def image(request: Request, key: str, number: int, side: str):
    job = page_job(request, key, number)
    if side not in ('original', 'repaired', 'difference'):
        raise HTTPException(404, 'Picture not found.')
    return await run_pdf(request.app, picture, job, number, side)


def line_data(job, number):
    with (
        closing(pdfium.PdfDocument(job.original)) as original,
        closing(pdfium.PdfDocument(job.repaired)) as repaired,
        closing(original[number - 1]) as left,
        closing(repaired[number - 1]) as right,
        closing(left.get_textpage()) as before,
        closing(right.get_textpage()) as after,
    ):
        boxes = {}
        for word in _read_page(left, {}):
            boxes[word.line] = _union(boxes.get(word.line, word.box), word.box)
        lines = []
        for box in boxes.values():
            bounds = (box[0] - .5, box[1] - .5, box[2] + .5, box[3] + .5)
            lines.append({
                'box': device_box(left, bounds),
                'original': before.get_text_bounded(*bounds).strip(),
                'repaired': after.get_text_bounded(*bounds).strip(),
            })
        words = re.findall(r'[\u0900-\u0963\u0972-\u097f]{4,}', after.get_text_bounded())
        stored = before.get_text_bounded()
        suggestions = [word for word in dict.fromkeys(words) if word not in stored][:5]
        review = []
        for field in ('doubtful_words', 'unrepaired_words'):
            for entry in job.report[field]:
                if entry['page'] == number:
                    review.append({
                        'box': device_box(left, entry['box']),
                        'reading': entry.get('result', ''),
                        'stored': entry['stored_text'],
                        'reason': entry.get('reason', ''),
                    })
        return {'lines': lines, 'suggestions': suggestions, 'review': review}


@app.get('/api/jobs/{key}/pages/{number}')
async def page_data(request: Request, key: str, number: int):
    return await run_pdf(request.app, line_data, page_job(request, key, number), number)


def matches(path, number, query):
    boxes = []
    count = 0
    if query:
        with (
            closing(pdfium.PdfDocument(path)) as document,
            closing(document[number - 1]) as page,
            closing(page.get_textpage()) as text,
            closing(text.search(query)) as search,
        ):
            while (match := search.get_next()) is not None:
                count += 1
                for i in range(text.count_rects(*match)):
                    boxes.append(device_box(page, text.get_rect(i)))
    return {'count': count, 'boxes': boxes}


def search_page(job, number, query):
    return {side: matches(path, number, query) for side, path in (
        ('original', job.original), ('repaired', job.repaired)
    )}


@app.get('/api/jobs/{key}/pages/{number}/search')
async def search(request: Request, key: str, number: int, q: str = Query('', max_length=120)):
    return await run_pdf(request.app, search_page, page_job(request, key, number),
                         number, unicodedata.normalize('NFC', q.strip()).replace('\x00', ''))


@app.get('/api/jobs/{key}/download/{kind}')
async def download(request: Request, key: str, kind: str):
    job = get_job(request, key, 'ready')
    if kind == 'pdf':
        data = await run_pdf(request.app, job.repaired.read_bytes)
        return Response(data, media_type='application/pdf',
                        headers={'Content-Disposition': 'attachment; filename="repaired.pdf"'})
    if kind == 'report':
        return Response(json.dumps(job.report, ensure_ascii=False, indent=2),
                        media_type='application/json',
                        headers={'Content-Disposition': 'attachment; filename="report.json"'})
    raise HTTPException(404, 'Download not found.')


def serve(port):
    import uvicorn
    uvicorn.run(app, host='0.0.0.0' if HOSTED else '127.0.0.1', port=port, http='h11', loop='asyncio', ws='none')
