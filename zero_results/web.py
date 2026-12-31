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
from urllib.parse import unquote
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import pikepdf
import pypdfium2 as pdfium
from pypdfium2 import raw
from PIL import ImageChops

from .check import SCAN_KINDS, check, crop, proof_found
from .pdf import SignedPDFError, _read_page, _union, repair
from .respell import respell


STATIC = Path(__file__).with_name('static')
MAX_BYTES = 40_000_000
HOSTED = os.environ.get('RENDER_EXTERNAL_HOSTNAME')  # set by the free host of the public demo
MAX_PAGES = 40 if HOSTED else 400  # the free host has little memory
MAX_JOBS = 20
LIFETIME = 900 if HOSTED else 3600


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



@dataclass
class CheckJob(Job):
    name: str = ''
    after: dict | None = None
    repair_message: str = ''
    downloadable: bool = False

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
        return 'clean', report['finding'], report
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
        app.state.checks = {}
        app.state.pdf_lock = asyncio.Lock()

        async def expire():
            while True:
                await asyncio.sleep(5)
                for jobs in (app.state.jobs, app.state.checks):
                    for key, job in list(jobs.items()):
                        if job.expires <= monotonic() and job.state not in ('uploading', 'queued', 'working'):
                            del jobs[key]
                            await run_pdf(app, shutil.rmtree, job.folder, True)

        cleanup = asyncio.create_task(expire())
        try:
            yield
        finally:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup
            await asyncio.gather(*(job.task for jobs in (app.state.jobs, app.state.checks)
                                   for job in jobs.values() if job.task))


async def run_pdf(app, function, *args, on_start=None):
    # PDFium calls, including those inside the engine, must never overlap.
    async with app.state.pdf_lock:
        if on_start:
            on_start()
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
    return FileResponse(STATIC / 'check.html')


@app.get('/repair')
def repair_page():
    return FileResponse(STATIC / 'index.html')


@app.get('/api/sample')
def sample_available():
    return {'available': (STATIC / 'sample.pdf').is_file(), 'hosted': bool(HOSTED), 'max_pages': MAX_PAGES}


def new_job(app, *, name=None):
    key = uuid4().hex
    folder = app.state.folder / key
    folder.mkdir()
    if name is None:
        job = Job(folder, monotonic() + LIFETIME)
        app.state.jobs[key] = job
    else:
        job = CheckJob(folder, monotonic() + LIFETIME, name=name)
        app.state.checks[key] = job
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
    await receive_pdf(request, request.app.state.jobs, key, job)
    start(request.app, job)
    return {'id': key}


async def receive_pdf(request, jobs, key, job):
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
        del jobs[key]
        shutil.rmtree(job.folder)
        raise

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
                        'doubtful': field == 'doubtful_words',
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


REPAIR_UNAVAILABLE = ("This tool can't repair this kind of file. Ask for the original "
                      "document and export it again, then check it here.")
CHECK_FIELDS = ('found', 'words', 'share', 'verdict')


def check_capacity(app):
    return sum(job.state in ('uploading', 'queued') for job in app.state.checks.values()) < MAX_JOBS


def queue_full():
    return PlainTextResponse('Too many checks are waiting. Try again shortly.', status_code=503)


def check_original(job, sample):
    if sample is not None:
        with sample.open('rb') as source, job.original.open('wb') as target:
            data = source.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError('Choose a PDF no larger than 40 MB.')
            target.write(data)
    try:
        with pikepdf.open(job.original, attempt_recovery=False) as document:
            if len(document.pages) > MAX_PAGES:
                raise ValueError(f'Choose a PDF with {MAX_PAGES} pages or fewer.')
    except pikepdf.PasswordError as exc:
        raise ValueError('This PDF is encrypted. Upload an unlocked copy.') from exc
    except pikepdf.PdfError as exc:
        raise ValueError('This file is not a readable PDF.') from exc
    return check(job.original)


def check_repair(job):
    kind = job.report['kind']
    picture_words = 0
    if kind == 'old font':
        report = repair(job.original, job.repaired, force=True)
    else:
        report = {}
    if not report.get('fonts_repaired'):
        report = respell(job.original, job.repaired, force=True, kind=kind)
        picture_words = report['words_replaced']
        if not picture_words:
            return None, REPAIR_UNAVAILABLE
    if not job.repaired.is_file() or any(report.get('pixels_differing', ())):
        return None, REPAIR_UNAVAILABLE
    result = check(job.repaired)
    after = {field: result[field] for field in CHECK_FIELDS}
    after['same_proof_found'] = bool(job.report['proof'] and
                                    proof_found(job.repaired, job.report['proof']))
    if report.get('signature'):
        after['signed'] = True
    if kind in SCAN_KINDS:
        after.update(mode=report['mode'], picture_words=picture_words)
        return after, ''
    if after['same_proof_found'] or after['found'] > job.report['found']:
        after['picture_words'] = picture_words
        return after, ''
    message = 'The example word is still missing.'
    return after, message


def start_check(app, job, *, sample=None, repairing=False):
    job.state, job.message = 'queued', 'Waiting to repair…' if repairing else 'Waiting to check…'

    def started():
        job.state = 'working'
        job.message = 'Repairing and checking the result…' if repairing else 'Reading and searching the PDF…'

    async def work():
        try:
            if repairing:
                job.after, job.repair_message = await run_pdf(app, check_repair, job, on_start=started)
                job.downloadable = job.after is not None
            else:
                job.report = await run_pdf(app, check_original, job, sample, on_start=started)
        except (ValueError, RuntimeError, OSError, pdfium.PdfiumError) as exc:
            if isinstance(exc, FileNotFoundError) and exc.filename in ('tesseract', 'pdftotext'):
                message = f'{exc.filename} is required to check PDFs.'
            elif isinstance(exc, ValueError) or str(exc) == "Hindi OCR data isn't installed":
                message = str(exc)
            else:
                message = 'This PDF could not be checked.'
            if repairing:
                job.repair_message = message
            else:
                job.state, job.message = 'error', message
        except Exception:
            if repairing:
                job.repair_message = 'The repaired PDF could not be verified.'
            else:
                job.state, job.message = 'error', 'This PDF could not be checked.'
        finally:
            job.expires = monotonic() + LIFETIME
            if job.report:
                job.state, job.message = 'ready', job.repair_message or 'Check complete.'

    job.task = asyncio.create_task(work())


@app.post('/api/check', status_code=202)
async def upload_check(request: Request):
    if not check_capacity(request.app):
        return queue_full()
    declared = request.headers.get('content-length')
    if declared and declared.isdecimal() and int(declared) > MAX_BYTES:
        raise HTTPException(413, 'Choose a PDF no larger than 40 MB.')
    name = unquote(request.headers.get('x-filename', ''))[:120].strip() or 'Uploaded PDF'
    key, job = new_job(request.app, name=name)
    await receive_pdf(request, request.app.state.checks, key, job)
    start_check(request.app, job)
    return {'id': key}


def get_check(request, key):
    job = request.app.state.checks.get(key)
    if job is None or (job.expires <= monotonic() and job.state not in ('queued', 'working')):
        raise HTTPException(404, 'This upload expired. Upload the PDF again.')
    return job


@app.get('/api/check/{key}')
async def check_status(request: Request, key: str):
    job = get_check(request, key)
    state = 'queued' if job.state == 'uploading' else job.state
    data = {'state': state, 'message': job.message, 'name': job.name}
    if job.report:
        report = job.report
        proof = report['proof']
        data.update({field: report[field] for field in (*CHECK_FIELDS, 'pages', 'missing', 'kind')})
        data['proof'] = {field: proof[field] for field in ('word', 'page')} if proof else None
        data['can_repair'] = (bool(report['kind']) and not job.repair_message
                              and job.after is None)
        if job.after is not None:
            data['after'] = job.after
        if job.repair_message:
            data['repair_message'] = job.repair_message
        data['downloadable'] = job.downloadable
    return data


@app.get('/api/check/{key}/proof')
async def check_proof(request: Request, key: str):
    job = get_check(request, key)
    if not job.report or not job.report['proof']:
        raise HTTPException(404, 'Example word not found.')
    return Response(await run_pdf(request.app, crop, job.original, job.report['proof']),
                    media_type='image/png')


@app.post('/api/check/{key}/repair', status_code=202)
async def repair_check(request: Request, key: str):
    job = get_check(request, key)
    if job.state != 'ready' or not job.report or not job.report['kind']:
        raise HTTPException(409, 'This file is unavailable for repair.')
    if job.after is None and not job.repair_message:
        if not check_capacity(request.app):
            return queue_full()
        start_check(request.app, job, repairing=True)
    return {'id': key}


@app.get('/api/check/{key}/download')
async def check_download(request: Request, key: str):
    job = get_check(request, key)
    if not job.downloadable:
        raise HTTPException(404, 'Repaired file not found.')
    return Response(await run_pdf(request.app, job.repaired.read_bytes), media_type='application/pdf',
                    headers={'Content-Disposition': 'attachment; filename="repaired.pdf"'})


def check_samples():
    folder = STATIC / 'samples'
    try:
        metadata = json.loads((folder / 'samples.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        metadata = {}
    if isinstance(metadata, list):
        metadata = {item.get('file', item.get('filename')): item for item in metadata if isinstance(item, dict)}
    if not isinstance(metadata, dict):
        metadata = {}
    for path in sorted(folder.glob('*.pdf')):
        if not path.is_file():
            continue
        item = metadata.get(path.name)
        item = item if isinstance(item, dict) else {}
        source = item.get('source', '')
        if not isinstance(source, str) or not re.match(r'^https?://[^\s]+$', source):
            source = ''
        title = item.get('title')
        yield path, {'title': title if isinstance(title, str) and title else path.stem, 'source': source}


@app.get('/api/check-samples')
def list_check_samples():
    return [dict(id=i, **item) for i, (_, item) in enumerate(check_samples())]


@app.post('/api/check-samples/{n}', status_code=202)
async def start_sample_check(request: Request, n: int):
    samples = list(check_samples())
    if not 0 <= n < len(samples):
        raise HTTPException(404, 'Sample not found.')
    if not check_capacity(request.app):
        return queue_full()
    path, item = samples[n]
    key, job = new_job(request.app, name=item['title'][:120])
    start_check(request.app, job, sample=path)
    return {'id': key}


def serve(port):
    import uvicorn
    uvicorn.run(app, host='0.0.0.0' if HOSTED else '127.0.0.1', port=port, http='h11', loop='asyncio', ws='none')
