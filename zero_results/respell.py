"""Repair a modern Hindi text layer or add searchable words to pictures using two OCR readings."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from ctypes import byref, c_double
from dataclasses import replace
from functools import lru_cache
from math import atan2, cos, sin
from pathlib import Path
import os
import re
import shutil
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unicodedata

import pikepdf as pdf
import pypdfium2 as pdfium
from pypdfium2 import raw

from . import check
from .pdf import (SignedPDFError, _NEUTRAL, _font_aliases, _font_names, _glyph_font,
                  _neutral_map, _overlay, _project, _read_page, _union, _used_fonts,
                  render_scale, same_pixels, Word)

_CID = re.compile(r'\(cid(?::\s*\d+)?\)', re.I)
_JOINERS = '\u200c\u200d'
_PUNCTUATION = "।॥,.;:()[]{}'\"“”‘’-–—/|!?…"


@lru_cache(maxsize=512)
def _hindi_char(char):
    return (unicodedata.name(char, '').startswith('DEVANAGARI ')
            and unicodedata.category(char)[0] in 'LM')


def _candidate(text, hindi_font):
    return any(map(_hindi_char, text)) or (hindi_font and (
        _CID.search(text) or any(c == '\ufffd' or unicodedata.category(c) == 'Co' for c in text)
    ))


def _normal(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text)
                   if c not in _JOINERS and not c.isspace())


_device_box = check.device_box


def _ocr_read(image, folder, scale_x=1, scale_y=1):
    return [(word, conf, (x * scale_x, y * scale_y,
                          (x + w) * scale_x, (y + h) * scale_y))
            for word, conf, (x, y, w, h) in check.ocr(image, folder) if word and w and h]


def _overlap(a, b, axis):
    return max(0, min(a[axis + 2], b[axis + 2]) - max(a[axis], b[axis]))


def _same_line(a, b):
    ah, bh = a[3] - a[1], b[3] - b[1]
    return (_overlap(a, b, 1) >= .5 * min(ah, bh)
            and abs(a[1] + a[3] - b[1] - b[3]) <= max(ah, bh))


def _recognize(small, large, folder, *, scan=False):
    low = defaultdict(list)
    ratios = (large.width / small.width, large.height / small.height) if scan else (250 / 150,) * 2
    for word, _, box in _ocr_read(small, folder, *ratios):
        low[word].append(box)
    return [
        (word, box, conf >= 85 and (
            any(c.isalnum() for c in word) if scan else
            any(map(_hindi_char, word)) and all(_hindi_char(c) or c in _JOINERS for c in word))
         and any(_same_line(box, other) and _overlap(box, other, 0) >=
                 .65 * max(box[2] - box[0], other[2] - other[0]) for other in low[word]))
        for word, conf, box in _ocr_read(large, folder)
    ]


def _groups(boxes, recognized):
    # A connected component covers both split stored words and joined runs.
    # Include uncertain OCR boxes so they can veto partial replacement of a run.
    stored_links, ocr_links = defaultdict(list), defaultdict(list)
    bands = defaultdict(list)
    for j, (_, box, _) in enumerate(recognized):
        for band in range(int(box[1]) // 32, int(box[3]) // 32 + 1):
            bands[band].append(j)
    for i, a in enumerate(boxes):
        neighbors = {j for band in range(a[1] // 32, a[3] // 32 + 1) for j in bands[band]}
        for j in neighbors:
            _, b, _ = recognized[j]
            overlap = _overlap(a, b, 0)
            if overlap and overlap >= .6 * min(a[2] - a[0], b[2] - b[0]) and _same_line(a, b):
                stored_links[i].append(j)
                ocr_links[j].append(i)
    visited = set()
    for i in stored_links:
        if i in visited:
            continue
        stored, ocr = {i}, set()
        pending = [i]
        while pending:
            for j in stored_links[pending.pop()]:
                if j in ocr:
                    continue
                ocr.add(j)
                for k in ocr_links[j]:
                    if k not in stored:
                        stored.add(k)
                        pending.append(k)
        visited.update(stored)
        yield sorted(stored), sorted(ocr, key=lambda j: recognized[j][1][0])


def _rewrite(words, boxes, candidates, recognized):
    replacements, kept = {}, set(candidates)
    for indices, readings in _groups(boxes, recognized):
        if (not all(i in candidates for i in indices)
                or len({words[i].line for i in indices}) != 1
                or not all(recognized[j][2] for j in readings)):
            continue
        left = min(boxes[i][0] for i in indices)
        right = max(boxes[i][2] for i in indices)
        start, end = recognized[readings[0]][1][0], recognized[readings[-1]][1][2]
        if min(right, end) - max(left, start) < .75 * max(right - left, end - start):
            continue
        before = ' '.join(words[i].text for i in indices)
        body = _CID.sub('\ufffd', before)
        # OCR strips punctuation. Preserve stored punctuation at the edges and
        # leave mixed tokens alone when its position within the word is unknown.
        prefix = len(body) - len(body.lstrip(_PUNCTUATION))
        suffix = len(body.rstrip(_PUNCTUATION))
        core = body[prefix:suffix]
        if not core or not all(_hindi_char(c) or c in _JOINERS or c.isspace()
                               or c == '\ufffd' or unicodedata.category(c) == 'Co' for c in core):
            continue
        corrected = ' '.join(recognized[j][0] for j in readings)
        kept.difference_update(indices)
        if _normal(core) == _normal(corrected):
            continue
        box, span = words[indices[0]].box, words[indices[0]].span
        for i in indices[1:]:
            box, span = _union(box, words[i].box), _union(span, words[i].span)
        word = replace(words[indices[0]], box=box, span=span)
        result = body[:prefix] + corrected + body[suffix:]
        replacements[indices[0]] = (indices, word, before, result, len(readings))
    return replacements, len(kept)


def _render(page, dpi):
    return _render_at(page, dpi / 72)


def _render_at(page, scale):
    with closing(page.render(scale=scale, grayscale=True)) as bitmap:
        return bitmap.to_pil().copy()


def _font_keys(font, aliases):
    return {aliases.get(name, name) for name in _font_names(font) if name}


def _overlay_repairs(doc, pages, replacements, aliases, additions):
    changed = {pages[p][i].font for p, groups in enumerate(replacements)
               for indices, *_ in groups.values() for i in indices}
    fonts = [font for page in doc.pages for font in _used_fonts(page, page.obj.get('/Resources', {}))
             if _font_keys(font, aliases) & changed]
    names = set().union(*(_font_keys(font, aliases) for font in fonts))
    if not changed <= names:
        raise ValueError('Could not identify the fonts for the repaired words.')
    overlays, points = [], {32}
    for words, groups, extra in zip(pages, replacements, additions):
        consumed = {i for indices, *_ in groups.values() for i in indices}
        pairs = []
        for i, word in enumerate(words):
            if i in groups:
                _, combined, _, result, _ = groups[i]
                if result:
                    pairs.append((combined, result))
            elif i not in consumed and word.font in names:
                pairs.append((word, word.text))
        pairs.extend(extra)
        for _, value in pairs:
            points.update(map(ord, value))
        overlays.append(pairs)
    invisible, codes = _glyph_font(doc, points)
    cmaps = {}
    for font in fonts:
        width = 2 if font.Subtype == pdf.Name.Type0 else 1
        if width not in cmaps:
            cmaps[width] = doc.make_stream(_neutral_map(width, _NEUTRAL))
        font.ToUnicode = cmaps[width]
    for page, pairs in zip(doc.pages, overlays):
        if pairs:
            _overlay(page, invisible, codes, pairs)


def _page_point(page, size, x, y):
    px, py = c_double(), c_double()
    if not raw.FPDF_DeviceToPage(page, 0, 0, *size, 0, round(x), round(y), byref(px), byref(py)):
        raise ValueError('Could not locate recognized text on the page.')
    return px.value, py.value


def _scan_words(page, size, words, boxes, recognized, pictures, junk):
    recognized = [(word, box, trusted) for word, box, trusted in recognized
                  if check.inside_picture(box, pictures)]
    blocked, removed = set(), set()
    for stored, readings in _groups(boxes, recognized):
        inside = [i for i in stored if check.inside_picture(boxes[i], pictures)]
        if not junk or len(inside) != len(stored):
            blocked.update(readings)
            continue
        for j in readings:
            word, box, trusted = recognized[j]
            if not trusted:
                continue
            overlapping = [i for i in inside if _same_line(boxes[i], box)
                           and _overlap(boxes[i], box, 0) >= .6 *
                           min(boxes[i][2] - boxes[i][0], box[2] - box[0])]
            removed.update(overlapping)

    replacements = {i: ([i], words[i], words[i].text, '', 0) for i in removed}
    additions, unsure, previous, line = [], 0, None, 0
    for j, (text, box, trusted) in enumerate(recognized):
        if not trusted:
            unsure += 1
            continue
        if j in blocked:
            continue
        x0, y0, x1, y1 = box
        start = _page_point(page, size, x0, y1)
        end = _page_point(page, size, x1, y1)
        opposite = _page_point(page, size, x1, y0)
        angle = atan2(end[1] - start[1], end[0] - start[0])
        bounds = (*map(min, start, opposite), *map(max, start, opposite))
        if previous is not None and not _same_line(previous, box):
            line += 1
        previous = box
        word = Word(text, '', False, bounds, line, angle, _project(bounds, cos(angle), sin(angle)))
        additions.append((word, text))
    return replacements, additions, unsure


def respell(src, dst, *, progress=None, force=False, kind=None):
    """Write a pixel-identical PDF and report changes. Call progress(done, total) per page."""
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError('The output would overwrite the input')
    with pdf.open(src) as doc, closing(pdfium.PdfDocument(src)) as original:
        count = len(doc.pages)
        report = dict(pages=count, words_seen=0, words_replaced=0, words_kept_unsure=0,
                      pixels_differing=[0] * count, changes=[])
        if any(isinstance(obj, pdf.Dictionary) and '/ByteRange' in obj and '/Contents' in obj
               for obj in doc.objects):
            report['signature'] = 'Repairing breaks the digital signature'
            if not force:
                raise SignedPDFError({**report, 'status': 'Signed PDF. No output written.'})
        aliases = _font_aliases(doc)
        pages, pictures, full_images = [], [], []
        for i in range(count):
            with closing(original[i]) as page:
                pages.append(_read_page(page, aliases))
                pictures.append(list(check.picture_boxes(page)))
                full_images.append(check.mostly_picture(page, pictures[-1]))
        scan = kind in check.SCAN_KINDS
        if kind is None and any(pictures) and not any(
                check.DEVANAGARI.search(w.text) for words in pages for w in words):
            scan = not check.old_fonts(src, range(count))
        if not any(pages) and not scan:
            raise ValueError('This file has no text or pictures to repair.')
        report['mode'] = 'scan' if scan else 'respell'
        hindi_fonts = {w.font for words in pages for w in words if any(map(_hindi_char, w.text))}
        replacements, additions = [], []
        workers = max(1, int(os.environ.get('CHECK_WORKERS', '3')))
        with TemporaryDirectory() as folder, ThreadPoolExecutor(workers) as pool:
            for first in range(0, count, workers):
                jobs = []
                for i in range(first, min(first + workers, count)):
                    words = pages[i]
                    if scan and not pictures[i]:
                        jobs.append((i, [], set(), None, None, []))
                        continue
                    candidates = {j for j, w in enumerate(words)
                                  if _candidate(w.text, w.font in hindi_fonts)}
                    if not scan:
                        report['words_seen'] += len(candidates)
                    work = Path(folder) / str(i)
                    work.mkdir()
                    with closing(original[i]) as page:
                        if scan:
                            scale = render_scale(page, 250)
                            small, large = _render_at(page, scale * .6), _render_at(page, scale)
                        else:
                            small, large = _render(page, 150), _render(page, 250)
                        boxes = [_device_box(page, large.size, w.box) for w in words]
                        regions = [_device_box(page, large.size, box) for box in pictures[i]] if scan else []
                    jobs.append((i, boxes, candidates, pool.submit(
                        _recognize, small, large, work, scan=scan), large.size, regions))
                for i, boxes, candidates, future, size, regions in jobs:
                    extra = []
                    if scan:
                        groups, unsure = {}, 0
                        if future is not None:
                            junk = full_images[i] and not any(
                                check.DEVANAGARI.search(word.text) for word in pages[i])
                            with closing(original[i]) as page:
                                groups, extra, unsure = _scan_words(
                                    page, size, pages[i], boxes, future.result(), regions, junk)
                        report['words_seen'] += len(extra) + unsure
                        changes = [(word, '', text, 1) for word, text in extra]
                    else:
                        groups, unsure = _rewrite(pages[i], boxes, candidates, future.result())
                        changes = [entry[1:] for entry in groups.values()]
                    replacements.append(groups)
                    additions.append(extra)
                    report['words_kept_unsure'] += unsure
                    for word, before, after, size in changes:
                        report['words_replaced'] += size
                        if len(report['changes']) < 2000:
                            report['changes'].append(dict(page=i + 1, box=word.box,
                                                          before=before, after=after))
                    if progress is not None:
                        progress(i + 1, count)

        with NamedTemporaryFile(dir=dst.parent, suffix='.pdf', delete=False) as temp:
            output = Path(temp.name)
        try:
            if report['words_replaced']:
                _overlay_repairs(doc, pages, replacements, aliases, additions)
                doc.save(output, fix_metadata_version=False, encryption=doc.is_encrypted)
            else:
                shutil.copyfile(src, output)
            report['pixels_differing'] = same_pixels(src, output, dpi=150, capped=scan)
            if any(report['pixels_differing']):
                raise ValueError('Pixels differ. No output written.')
            os.replace(output, dst)
        finally:
            output.unlink(missing_ok=True)
    return report
