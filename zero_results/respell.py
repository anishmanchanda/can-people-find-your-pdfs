"""Repair a modern Hindi text layer or add searchable words to pictures using two OCR readings."""
from collections import Counter, defaultdict, deque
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
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unicodedata
from xml.etree import ElementTree

import pikepdf as pdf
import pypdfium2 as pdfium
from pypdfium2 import raw
from PIL import Image, ImageFilter, ImageOps

from . import check
from .legacy import invalid_hindi
from .pdf import (SignedPDFError, _NEUTRAL, repair as pdf_repair, _font_aliases, _font_names, _glyph_font,
                  _neutral_map, _overlay, _project, _read_page, _union, _used_fonts, _without_subset,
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


_COMMON_WORDS = frozenset(map(_normal, """
का के की को में से ने पर तक लिए लिये द्वारा प्रति बिना सहित समेत खिलाफ बीच बाहर
अंदर ऊपर नीचे आगे पीछे पास साथ बाद पहले दौरान ओर तरफ यहाँ वहां वहाँ इधर उधर
है हैं हूँ हो था थी थे थीं होना हुए हुई हुआ होंगे होगा होगी हों होने होकर
कर करते करता करती करें करना किया किये किए गई गए गया गयी गईं जाए जाएँ जाता
जाती जाते जाना जाएंगी जाएगा सकती सकता सकते सके चाहिए रहती रहता रहे रही रहा
और या अथवा एवं तथा कि लेकिन परंतु किन्तु किंतु मगर बल्कि क्योंकि इसलिए अतः तो भी
ही नहीं न मत हाँ यदि अगर जब तब जहाँ जैसे वैसे जबकि ताकि यद्यपि फिर
यह वह ये वे इस उस इन उन इसे उसे इन्हें उन्हें इसका उसका उनके इसके अपनी
अपना अपने हम मैं आप तुम कौन क्या क्यों कैसे कहाँ कब कोई कुछ सब सभी
हर अन्य एक ऐसा ऐसी ऐसे जिन जो जिस जिसे जिनके जितना उतना इतना कई मात्र
""".split()))


def _valid_hindi(text):
    return _hindi_word(text) and all(
        any(c.isalpha() for c in part) and not invalid_hindi(part)
        for part in _normal(text).split('-')
    )


def _replacement_confidence(text):
    return 92 if sum(_hindi_char(c) and c.isalpha() for c in text) <= 3 else 85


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


def _agrees(box, other):
    return (_same_line(box, other) and _overlap(box, other, 0) >=
            .65 * max(box[2] - box[0], other[2] - other[0]))


def _hindi_word(word):
    return any(map(_hindi_char, word)) and all(_hindi_char(c) or c in _JOINERS + '-' for c in word)


def _line_regions(image, readings, retry, *, split_columns=False):
    ratio = 350 / 250
    regions = set()
    for box in retry:
        height = box[3] - box[1]
        line = [box]
        line.extend(other for _, _, other in readings if _same_line(box, other)
                    and .6 * height <= other[3] - other[1] <= 1.7 * height)
        segments = []
        for other in sorted(line):
            if segments and (not split_columns or other[0] - segments[-1][2] <= 1.5 * height):
                segments[-1] = _union(segments[-1], other)
            else:
                segments.append(other)
        segment = next(other for other in segments if other[0] <= box[0] <= other[2])
        x0, y0, x1, y1 = (round(v * ratio) for v in segment)
        regions.add((max(0, x0 - 4), max(0, y0 - 3),
                     min(image.width, x1 + 4), min(image.height, y1 + 3)))
    return sorted(regions, key=lambda b: (b[1], b[0], b[3], b[2]))


def _line_readings(image, readings, retry, folder):
    # Check ordinary and thickened glyphs at the same resolution. Neither
    # rendering can corroborate the other.
    ratio = 350 / 250
    crops = _line_regions(image, readings, retry)
    pad = 12
    images = []
    for crop in crops:
        line = image.crop(crop)
        images.append(ImageOps.expand(line, border=pad, fill=255))
        images.append(ImageOps.expand(line.filter(ImageFilter.MinFilter(3)), border=pad, fill=255))
    for index, word, conf, (x, y, w, h) in check.ocr_lines(images, folder):
        left, top, _, _ = crops[index // 2]
        dx, dy = left - pad, top - pad
        if word and w and h:
            yield word, conf, ((x + dx) / ratio, (y + dy) / ratio,
                               (x + w + dx) / ratio, (y + h + dy) / ratio)


def _table_readings(image, readings, retry, folder):
    # Pack only lines with unresolved words into one Tesseract call.
    ratio = 350 / 250
    crops = []
    for box in _line_regions(image, readings, retry, split_columns=True):
        if crops and _agrees(crops[-1], box):
            crops[-1] = _union(crops[-1], box)
        else:
            crops.append(box)
    pad = 20
    atlas = Image.new('L', (max(r - l for l, _, r, _ in crops) + 2 * pad,
                            pad + sum(b - t + pad for _, t, _, b in crops)), 255)
    offsets = []
    at = pad
    for left, top, right, bottom in crops:
        atlas.paste(image.crop((left, top, right, bottom)), (pad, at))
        offsets.append((at, at + bottom - top, left - pad, top - at))
        at += bottom - top + pad
    for word, conf, (x, y, w, h) in check.ocr(atlas, folder, psm=6, languages='hin'):
        for top, bottom, dx, dy in offsets:
            if top <= y + h / 2 < bottom and word and w and h:
                yield word, conf, ((x + dx) / ratio, (y + dy) / ratio,
                                   (x + w + dx) / ratio, (y + h + dy) / ratio)
                break


def _context_readings(image, retry, folder):
    # Use a block layout for lines with broken word boxes or table rules.
    # The extra context helps Tesseract locate the baseline.
    ratio = 350 / 250
    margin = 35
    bands = []
    for _, y0, _, y1 in sorted(retry, key=lambda box: box[1]):
        top = max(0, int(y0 * ratio) - margin)
        bottom = min(image.height, int(y1 * ratio) + margin)
        if bands and top < bands[-1][1]:
            bands[-1] = bands[-1][0], max(bottom, bands[-1][1])
        else:
            bands.append((top, bottom))

    pad = 20
    canvas = Image.new('L', (image.width, pad + sum(b - t + pad for t, b in bands)), 255)
    offsets = []
    y = pad
    for top, bottom in bands:
        canvas.paste(image.crop((0, top, image.width, bottom)), (0, y))
        offsets.append((y, y + bottom - top, top - y))
        y += bottom - top + pad
    for word, conf, (x, y, w, h) in check.ocr(canvas, folder):
        for top, bottom, dy in offsets:
            if top <= y + h / 2 < bottom and word and w and h:
                yield word, conf, (x / ratio, (y + dy) / ratio,
                                   (x + w) / ratio, (y + h + dy) / ratio)
                break


def _recognize(small, large, folder, *, scan=False, detail=None, parallel=False):
    ratios = (large.width / small.width, large.height / small.height) if scan else (250 / 150,) * 2
    if parallel:
        low_folder = Path(folder) / 'low'
        low_folder.mkdir()
        with ThreadPoolExecutor(1) as pool:
            low_job = pool.submit(_ocr_read, small, low_folder, *ratios)
            readings = _ocr_read(large, folder)
            small_readings = low_job.result()
    else:
        small_readings = _ocr_read(small, folder, *ratios)
        readings = _ocr_read(large, folder)
    low = defaultdict(list)
    for word, conf, box in small_readings:
        low[word if scan else _normal(word)].append((conf, box))
    result, retry, priority_retry = [], [], []
    needs_context = False
    for word, conf, box in readings:
        peers = [score for score, other in low[word if scan else _normal(word)] if _agrees(box, other)]
        best = max([conf, *peers])
        trusted = (any(c.isalnum() for c in word) and bool(peers)
                   and (conf if scan else best) >= 85)
        result.append((word, box, (conf if scan else best) if trusted else 0))
        if detail is not None and _hindi_word(word) and not trusted and (conf >= 85 or peers or len(word) >= 3):
            retry.append(box)
            if conf >= 85 or peers:
                priority_retry.append(box)
            needs_context |= bool(peers)
    if detail is None:
        return result
    coarse_only = [box for word, conf, box in small_readings if conf >= 85 and _hindi_word(word)
                   and not any(_hindi_word(text) and _agrees(box, other) for text, _, other in readings)]
    if not retry and not coarse_only:
        return result

    # Batch densely spaced retries and table cells into one block. Isolated
    # line crops retain more context for the smaller batches.
    compact = len(coarse_only) * 2 >= len(retry) or len(retry) >= 32
    context = retry + coarse_only if needs_context else coarse_only
    if compact:
        missing = [box for word, conf, box in small_readings if conf >= 85 and _hindi_word(word)
                   and not any(_agrees(box, other) for _, other, trusted in result if trusted)]
        table_retry = priority_retry + missing
        high = list(_table_readings(detail, readings, table_retry, folder)) if table_retry else []
    elif parallel and retry and context:
        with ThreadPoolExecutor(1) as pool:
            isolated = pool.submit(list, _line_readings(detail, readings, retry, folder))
            contextual = list(_context_readings(detail, context, folder))
            high = isolated.result()
            high.extend(contextual)
    else:
        high = list(_line_readings(detail, readings, retry, folder)) if retry else []
        if context:
            high.extend(_context_readings(detail, context, folder))
    for i, (word, conf, box) in enumerate(readings):
        if result[i][2] or box not in retry:
            continue
        scores = [score for text, score, other in high
                  if _normal(word) == _normal(text) and _agrees(box, other)]
        if scores and max(conf, *scores) >= 85:
            result[i] = word, box, max(conf, *scores)
    for text, score, box in high:
        if not _hindi_word(text) or any(_agrees(box, other) for _, other, trusted in result if trusted):
            continue
        peers = [conf for conf, other in low[_normal(text)] if _agrees(box, other)]
        if peers and max(score, *peers) >= 85:
            result.append((text, box, max(score, *peers)))
    return result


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


def _word_piece(word, text, boxes):
    box = boxes[0]
    for other in boxes[1:]:
        box = _union(box, other)
    return replace(word, text=text, box=box, span=_project(box, cos(word.angle), sin(word.angle)))


def _trusted_readings(recognized):
    # A second OCR layout can bound the same printed word more tightly.
    # Keep the wider reading when the smaller box largely sits inside it.
    by_text = defaultdict(list)
    agreed = sorted(((text, box, score) for text, box, score in recognized if score),
                    key=lambda reading: reading[1][2] - reading[1][0], reverse=True)
    for text, box, score in agreed:
        peers = by_text[_normal(text)]
        if not any(_same_line(box, other) and _overlap(box, other, 0) >= .65 * (box[2] - box[0])
                   for _, other, _ in peers):
            peers.append((text, box, score))
    return [reading for peers in by_text.values() for reading in peers]


def _matches(words, centers, trusted):
    """Map each trusted reading to the stored glyphs it covers."""
    bands = defaultdict(list)
    for j, (_, box, _) in enumerate(trusted):
        for band in range(int(box[1]) // 32, int(box[3]) // 32 + 1):
            bands[band].append(j)

    matches = defaultdict(list)
    for i, points in enumerate(centers):
        for k, (x, y) in enumerate(points):
            inside = [j for j in bands[int(y) // 32]
                      if trusted[j][1][0] <= x <= trusted[j][1][2]
                      and trusted[j][1][1] <= y <= trusted[j][1][3]]
            if inside:
                j = min(inside, key=lambda j: abs(2*y - trusted[j][1][1] - trusted[j][1][3]))
                matches[j].append((i, k))

    for j, indices in matches.items():
        text, _, score = trusted[j]
        if not _hindi_word(text):
            continue
        # A table cell's OCR box can cover both a date and a Hindi label
        # on the next baseline. Keep the Latin or numeric line in that case.
        hindi_lines = {words[i].line for i, k in indices if _hindi_char(words[i].text[k])}
        if hindi_lines:
            indices = [(i, k) for i, k in indices
                       if words[i].line in hindi_lines or not words[i].text.isascii()]
        if indices:
            yield text, score, indices


def _stored_keys(words, indices):
    covered = defaultdict(list)
    for i, k in indices:
        covered[i].append(k)
    for i, positions in covered.items():
        stored = words[i].text
        text = stored.strip(_PUNCTUATION)
        if _valid_hindi(text):
            start = len(stored) - len(stored.lstrip(_PUNCTUATION))
            complete = positions[0] <= start and positions[-1] >= start + len(text) - 1
            yield _normal(text), complete


def _document_evidence(pages, matches, trusted_pages):
    counts = Counter(_normal(text) for trusted in trusted_pages for text, _, _ in trusted
                     if _hindi_word(text))
    # Deleting one character indexes insertions, deletions and substitutions.
    frequent = {text for text, count in counts.items() if count >= 3 and _valid_hindi(text)}
    deletions = {(i, text[:i] + text[i + 1:]) for text in frequent for i in range(len(text))}
    shortened = {text for _, text in deletions}
    rare = {text for text, count in counts.items() if count == 1 and (
        text in shortened or any(
            (i, text[:i] + text[i + 1:]) in deletions or text[:i] + text[i + 1:] in frequent
            for i in range(len(text))))}

    confirmed, contradicted = set(), Counter()
    for words, readings in zip(pages, matches):
        for text, _, indices in readings:
            key = _normal(text)
            stored_keys = set(_stored_keys(words, indices))
            if any(stored == key for stored, _ in stored_keys):
                confirmed.add(key)
            if key not in rare and _valid_hindi(text):
                contradicted.update(stored for stored, complete in stored_keys
                                    if complete and stored != key)
    keep = (counts.keys() | _COMMON_WORDS) - {
        text for text, count in contradicted.items() if count >= 3 and text not in confirmed}
    return keep, rare


def _rewrite(words, glyphs, recognized, trusted, matches, keep, rare):
    owners, corrected, changes = set(), {}, []
    hindi_fonts, changed_fonts = set(), set()
    unsure = sum(not score and _hindi_word(text) for text, _, score in recognized)
    for text, score, indices in matches:
        hindi_fonts.update(words[i].font for i, _ in indices)
        before = ''.join(words[i].text[k] for i, k in indices)
        same = _normal(before) == _normal(text)
        fonts = {words[i].font for i, _ in indices}
        if same and (len({i for i, _ in indices}) == 1 or len(fonts) != 1):
            continue
        # Preserve correct complete stored words when the OCR box clipped an edge.
        if any(_normal(words[i].text.strip(_PUNCTUATION)) == _normal(text) for i, _ in indices):
            continue
        if not same and (score < _replacement_confidence(text) or _normal(text) in rare
                         or any(key in keep for key, _ in _stored_keys(words, indices))
                         or (_valid_hindi(before) and _normal(before) in keep)):
            unsure += 1
            continue
        first = indices[0]
        word = _word_piece(words[first[0]], before if same else text,
                           [glyphs[i][k][0] for i, k in indices])
        corrected[first] = word, not same
        owners.update(indices)
        if not same:
            changed_fonts.update(fonts)
            changes.append((word, before, text, 1))

    pieces = []
    for i, word in enumerate(words):
        start = 0
        for k in range(len(word.text) + 1):
            index = i, k
            if k < len(word.text) and index not in owners:
                continue
            if start < k:
                piece = word if start == 0 and k == len(word.text) else _word_piece(
                    word, word.text[start:k], [box for box, _ in glyphs[i][start:k]])
                pieces.append((piece, False))
            if index in corrected:
                pieces.append(corrected[index])
            start = k + 1
    seen = sum(_candidate(w.text, w.font in hindi_fonts) for w in words)
    seen += len({i for _, _, indices in matches
                 for i, _ in indices if not _candidate(words[i].text, words[i].font in hindi_fonts)})
    return pieces, changed_fonts, changes, seen, unsure, {text for text, _, _ in trusted}


def _lost_words(src, original, output, printed):
    lost = []
    poppler = shutil.which('pdftotext')
    with closing(pdfium.PdfDocument(output)) as repaired:
        for i, words in enumerate(printed):
            if not words:
                continue
            with (closing(original[i]) as before, closing(repaired[i]) as after,
                  closing(before.get_textpage()) as before_text,
                  closing(after.get_textpage()) as after_text):
                old = [check.norm(before_text.get_text_bounded())]
                new = [check.norm(after_text.get_text_bounded())]
            if poppler:
                old.append(check.norm(check.poppler(src, i)))
                new.append(check.norm(check.poppler(output, i)))
            lost.extend(dict(page=i + 1, word=word) for word in sorted(words)
                        if (_hindi_word(word) or sum(c.isalpha() for c in word) >= 3)
                        and any(check.norm(word) in text for text in old)
                        and not any(check.norm(word) in text for text in new))
    return lost


def _text_locations(texts, missing):
    spans = []
    start = 0
    for text in texts:
        spans.append((start, start + len(text)))
        start += len(text)
    stored = ''.join(texts)
    for text in sorted(missing):
        start = stored.find(text)
        yield text, [j for j, (left, right) in enumerate(spans)
                     if start >= 0 and left < start + len(text) and right > start]


def _layout(raw):
    # Poppler copies the PDF title and control characters through unescaped.
    text = re.sub(r'<head>.*?</head>', '', raw.decode('utf-8', 'replace'), count=1, flags=re.S)
    text = re.sub('[^\t\n\r -\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', text)
    return ElementTree.fromstring(text).find('.//{*}page')


def _poppler_words(src, page, index, missing):
    if not missing or not shutil.which('pdftotext'):
        return
    number = str(index + 1)
    result = subprocess.run(['pdftotext', '-f', number, '-l', number, '-cropbox',
                             '-bbox', src, '-'], capture_output=True, check=True)
    layout = _layout(result.stdout)
    if layout is None:
        return
    # Poppler reports top-left coordinates in points, including page rotation.
    # Map at a higher device resolution to retain fractional positions.
    size = tuple(round(float(layout.attrib[axis]) * 100) for axis in ('width', 'height'))
    nodes = layout.findall('{*}word')
    texts = [check.norm(node.text or '') for node in nodes]
    for text, indices in _text_locations(texts, missing):
        if not indices:
            continue
        boxes = [tuple(float(nodes[j].attrib[key]) * 100
                       for key in ('xMin', 'yMin', 'xMax', 'yMax')) for j in indices]
        box = boxes[0]
        for other in boxes[1:]:
            box = _union(box, other)
        yield _located_word(page, size, text, box, indices[0]), text


def _restore_lost(src, original, doc, pages, lost):
    by_page = defaultdict(set)
    for entry in lost:
        by_page[entry['page'] - 1].add(check.norm(entry['word']))

    overlays, points = {}, {32}
    for i, missing in by_page.items():
        words = pages[i]
        restore, unlocated = set(), set()
        for text, indices in _text_locations([check.norm(word.text) for word in words], missing):
            if indices:
                restore.update(indices)
            else:
                unlocated.add(text)
        overlays[i] = [(words[j], words[j].text) for j in sorted(restore)]
        with closing(original[i]) as page:
            overlays[i].extend(_poppler_words(src, page, i, unlocated))
        for _, text in overlays[i]:
            points.update(map(ord, text))

    font, codes = _glyph_font(doc, points)
    for i, pairs in overlays.items():
        if pairs:
            _overlay(doc.pages[i], font, codes, pairs)


def _render(page, dpi):
    return _render_at(page, dpi / 72)


def _render_at(page, scale):
    with closing(page.render(scale=scale, grayscale=True)) as bitmap:
        return bitmap.to_pil().copy()


def _font_keys(font, aliases):
    return {aliases.get(name, name) for name in _font_names(font) if name}


def _overlay_repairs(doc, pages, replacements, aliases, additions, modern, changed_fonts):
    changed = {pages[p][i].font for p, groups in enumerate(replacements)
               for indices, *_ in groups.values() for i in indices} | changed_fonts
    fonts = [font for page in doc.pages for font in _used_fonts(page, page.obj.get('/Resources', {}))
             if any(name in changed or _without_subset(name) in changed
                    for name in _font_keys(font, aliases))]
    names = set().union(*(_font_keys(font, aliases) for font in fonts))
    names.update(_without_subset(name) for name in names.copy())
    if not changed <= names:
        raise ValueError('Could not identify the fonts for the repaired words.')
    overlays, points = [], {32}
    for words, groups, extra, pieces in zip(pages, replacements, additions, modern):
        if pieces is not None:
            pairs = [(word, word.text) for word, corrected in pieces
                     if corrected or word.font in names]
        else:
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


def _located_word(page, size, text, box, line):
    x0, y0, x1, y1 = box
    start = _page_point(page, size, x0, y1)
    end = _page_point(page, size, x1, y1)
    opposite = _page_point(page, size, x1, y0)
    angle = atan2(end[1] - start[1], end[0] - start[0])
    bounds = (*map(min, start, opposite), *map(max, start, opposite))
    return Word(text, '', False, bounds, line, angle, _project(bounds, cos(angle), sin(angle)))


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
        if previous is not None and not _same_line(previous, box):
            line += 1
        previous = box
        additions.append((_located_word(page, size, text, box, line), text))
    return replacements, additions, unsure


def respell(src, dst, *, progress=None, force=False, kind=None):
    """Write a pixel-identical PDF and report changes. Call progress(done, total) per page."""
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError('The output would overwrite the input')
    with pdf.open(src) as doc, closing(pdfium.PdfDocument(src)) as original:
        count = len(doc.pages)
        report = dict(pages=count, words_seen=0, words_replaced=0, words_kept_unsure=0,
                      pixels_differing=[0] * count, changes=[], lost=[])
        if any(isinstance(obj, pdf.Dictionary) and '/ByteRange' in obj and '/Contents' in obj
               for obj in doc.objects):
            report['signature'] = 'Repairing breaks the digital signature'
            if not force:
                raise SignedPDFError({**report, 'status': 'Signed PDF. No output written.'})
        aliases = _font_aliases(doc)
        pages, glyphs, pictures, full_images = [], [], [], []
        for i in range(count):
            with closing(original[i]) as page:
                glyphs.append([])
                pages.append(_read_page(page, aliases, glyph_boxes=glyphs[-1]))
                pictures.append(list(check.picture_boxes(page)))
                full_images.append(check.mostly_picture(page, pictures[-1]))
        scan = kind in check.SCAN_KINDS
        if kind is None and any(pictures) and not any(
                check.DEVANAGARI.search(w.text) for words in pages for w in words):
            scan = not check.old_fonts(src, range(count))
        if not any(pages) and not scan:
            raise ValueError('This file has no text or pictures to repair.')
        report['mode'] = 'scan' if scan else 'respell'
        replacements, additions, modern, printed = [], [], [], []
        changed_fonts = set()
        workers = max(1, int(os.environ.get('CHECK_WORKERS', '3')))
        with TemporaryDirectory() as folder, ThreadPoolExecutor(workers) as pool:
            def submit_pages():
                jobs = deque()
                for i in range(count):
                    if len(jobs) == workers:
                        yield jobs.popleft()
                    words = pages[i]
                    if scan and not pictures[i]:
                        jobs.append(([], None, None, []))
                        continue
                    work = Path(folder) / str(i)
                    work.mkdir()
                    with closing(original[i]) as page:
                        if scan:
                            scale = render_scale(page, 250)
                            small, large = _render_at(page, scale * .6), _render_at(page, scale)
                        else:
                            small, large = _render(page, 150), _render(page, 250)
                        detail = None if scan else _render(page, 350)
                        if scan:
                            boxes = [_device_box(page, large.size, w.box) for w in words]
                        else:
                            boxes = []
                            for row in glyphs[i]:
                                device = [_device_box(page, large.size, ink) for _, ink in row]
                                boxes.append([((l + r) / 2, (t + b) / 2) for l, t, r, b in device])
                        regions = [_device_box(page, large.size, box) for box in pictures[i]] if scan else []
                    reading = pool.submit(_recognize, small, large, work, scan=scan,
                                          detail=detail, parallel=count == 1 and workers > 1)
                    jobs.append((boxes, reading, large.size, regions))
                yield from jobs

            readings_by_page = [(boxes, future.result() if future is not None else [], size, regions)
                                for boxes, future, size, regions in submit_pages()]
            if not scan:
                trusted_pages = [_trusted_readings(readings) for _, readings, _, _ in readings_by_page]
                matches = [list(_matches(words, boxes, trusted))
                           for words, (boxes, _, _, _), trusted in zip(pages, readings_by_page, trusted_pages)]
                keep, rare = _document_evidence(pages, matches, trusted_pages)

            for i, (boxes, readings, size, regions) in enumerate(readings_by_page):
                extra, pieces, printed_words = [], None, set()
                if scan:
                    groups, unsure = {}, 0
                    if regions:
                        junk = full_images[i] and not any(
                            check.DEVANAGARI.search(word.text) for word in pages[i])
                        printed_words = {text for text, _, agreed in readings if agreed}
                        with closing(original[i]) as page:
                            groups, extra, unsure = _scan_words(
                                page, size, pages[i], boxes, readings, regions, junk)
                    report['words_seen'] += len(extra) + unsure
                    changes = [(word, '', text, 1) for word, text in extra]
                else:
                    groups = {}
                    pieces, fonts, changes, seen, unsure, printed_words = _rewrite(
                        pages[i], glyphs[i], readings, trusted_pages[i], matches[i], keep, rare)
                    changed_fonts.update(fonts)
                    report['words_seen'] += seen
                modern.append(pieces)
                printed.append(printed_words)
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
                _overlay_repairs(doc, pages, replacements, aliases, additions, modern, changed_fonts)
                doc.save(output, fix_metadata_version=False, encryption=doc.is_encrypted)
            else:
                shutil.copyfile(src, output)
            report['lost'] = _lost_words(src, original, output, printed)
            if report['lost']:
                _restore_lost(src, original, doc, pages, report['lost'])
                doc.save(output, fix_metadata_version=False, encryption=doc.is_encrypted)
                report['lost'] = _lost_words(src, original, output, printed)
                if report['lost']:
                    raise ValueError(f"Searchable words would be lost: {report['lost']}")
            report['pixels_differing'] = same_pixels(src, output, dpi=150, capped=scan)
            if any(report['pixels_differing']):
                raise ValueError('Pixels differ. No output written.')
            os.replace(output, dst)
        finally:
            output.unlink(missing_ok=True)
    return report


def repair_kind(src, dst, kind):
    """Repair with the method that suits the fault check() found; None if nothing could be repaired."""
    if kind == 'old font':
        report = pdf_repair(src, dst, force=True)
        if report.get('fonts_repaired'):
            return report
    report = respell(src, dst, force=True, kind=kind)
    return report if report['words_replaced'] else None
