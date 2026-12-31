from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from ctypes import byref, c_double, create_string_buffer
from dataclasses import dataclass
from io import BytesIO
from math import atan2, ceil, cos, hypot, sin
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
import os
import re
import unicodedata

from fontTools import agl
from fontTools.cffLib import CFFFontSet
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont, TTLibError
from fontTools.pens.ttGlyphPen import TTGlyphPen
import numpy as np
import pikepdf as pdf
import pypdfium2 as pdfium
from pypdfium2 import raw

from .legacy import (CURLY_QUOTES, VERIFIED_DEL, decode_legacy, invalid_hindi, is_legacy_font,
                     legacy_family, quote_defaults)
from .shapes import quote_shape


@dataclass
class Word:
    text: str
    font: str
    legacy: bool
    box: tuple
    line: int
    angle: float
    span: tuple
    mark_swaps: tuple = ()


def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _project(box, c, s):
    points = [(x*c+y*s, -x*s+y*c) for x in box[::2] for y in box[1::2]]
    u, v = zip(*points)
    return min(u), min(v), max(u), max(v)


def _read_page(page, aliases, legacy_names=(), *, glyph_boxes=None):
    lines = {}
    with closing(page.get_textpage()) as tp:
        for i in range(raw.FPDFText_CountChars(tp)):
            if raw.FPDFText_IsGenerated(tp, i):
                continue
            code = raw.FPDFText_GetUnicode(tp, i)
            length = raw.FPDFText_GetFontInfo(tp, i, None, 0, None)
            if not length:
                continue
            name = create_string_buffer(length)
            raw.FPDFText_GetFontInfo(tp, i, name, length, None)
            font = name.value.decode('utf-8', 'replace')
            font = aliases.get(font, font)
            if 0 < code <= 0x10ffff:
                char = chr(code)
            else:
                char = _UNKNOWN_GLYPH
            size = abs(raw.FPDFText_GetFontSize(tp, i)) or 1
            x, y = c_double(), c_double()
            if not raw.FPDFText_GetCharOrigin(tp, i, byref(x), byref(y)):
                continue
            matrix = raw.FS_MATRIX()
            if raw.FPDFText_GetMatrix(tp, i, byref(matrix)):
                size *= hypot(matrix.c, matrix.d) or 1
            angle = round(atan2(matrix.b, matrix.a), 3)
            c, s = cos(angle), sin(angle)
            baseline = -x.value*s + y.value*c
            rect = raw.FS_RECTF()
            if not raw.FPDFText_GetLooseCharBox(tp, i, byref(rect)):
                continue
            box = rect.left, rect.bottom, rect.right, rect.top
            span = _project(box, c, s)
            advance = x.value*c + y.value*s
            bucket = round(baseline)
            line = None
            for near in (bucket, bucket - 1, bucket + 1):
                for candidate in lines.get((angle, near), ()):
                    if abs(candidate[0] - baseline) <= min(1.4, size * .16):
                        line = candidate
                        break
                if line is not None:
                    break
            if line is None:
                line = (baseline, angle, i, [])
                lines.setdefault((angle, bucket), []).append(line)
            ink = box
            if glyph_boxes is not None:
                left, bottom, right, top = (c_double() for _ in range(4))
                if (raw.FPDFText_GetCharBox(tp, i, byref(left), byref(right),
                                            byref(bottom), byref(top))
                        and left.value < right.value and bottom.value < top.value):
                    ink = left.value, bottom.value, right.value, top.value
            line[3].append((advance, (matrix.e, matrix.f, font), char, font, size, box, span, ink))

    words = []
    for line_no, (_, angle, _, chars) in enumerate(sorted(
        (line for group in lines.values() for line in group), key=lambda line: line[2]
    )):
        current = None
        after_space = False
        runs = []
        for char in chars:
            if not runs or runs[-1][-1][1] != char[1]:
                runs.append([])
            runs[-1].append(char)
        runs.sort(key=lambda run: min(ch[0] for ch in run))
        for advance, _, char, font, size, box, span, ink in (ch for run in runs for ch in run):
            if char.isspace():
                after_space = True
                continue
            legacy = is_legacy_font(font) or font in legacy_names
            floating_mark = (legacy and char in 'aqwZsS¡¢'
                             and span[2] - span[0] < size * .03)
            gap = span[0] - current.span[2] if current else 0
            if (current is None or font != current.font or gap > size * .25
                    or (after_space and not (floating_mark and abs(gap) < size * .025))):
                current = Word(char, font, legacy, box, line_no, angle, span)
                words.append(current)
                if glyph_boxes is not None:
                    glyph_boxes.append([])
            else:
                # A late, zero-width mark can be drawn at the start of the
                # next glyph. Keep drawing order for everything else.
                if (floating_mark and not after_space and len(current.text) >= 2
                        and previous_width > size * .14
                        and abs(advance - previous_advance) < size * .025):
                    current.mark_swaps += (len(current.text),)
                current.text += char
                current.box = _union(current.box, box)
                current.span = _union(current.span, span)
            if glyph_boxes is not None:
                glyph_boxes[-1].append((box, ink))
            previous_advance, previous_width = advance, span[2] - span[0]
            after_space = False
    return words


def read_words(path):
    with pdf.open(path) as structure, _extraction_source(structure, path) as source:
        with closing(pdfium.PdfDocument(source)) as doc:
            aliases = _font_aliases(structure)
            pages = [_page_words(doc, i, aliases) for i in range(len(doc))]
        _, names, _ = _classify_fonts(structure, aliases, pages)
        for words in pages:
            for word in words:
                word.legacy = word.font in names or word.legacy
        return pages


def _page_words(doc, i, aliases, legacy_names=()):
    with closing(doc[i]) as page:
        return _read_page(page, aliases, legacy_names)


def _cmap(width, operators):
    end = 'FF' * width
    start = '00' * width
    return (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
        '/CMapName /ZeroResults def\n/CMapType 2 def\n'
        f'1 begincodespacerange\n<{start}> <{end}>\nendcodespacerange\n'
        + operators + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
    ).encode('ascii')


def _neutral_map(width, value):
    blocks = []
    for start in range(0, 256 ** width, 100):
        codes = range(start, min(start + 100, 256 ** width))
        blocks.append(f'{len(codes)} beginbfchar\n')
        blocks.extend(f'<{code:0{width * 2}X}> <{value:04X}>\n' for code in codes)
        blocks.append('endbfchar\n')
    return _cmap(width, ''.join(blocks))


# PDFium phrase search and Poppler extraction both treat this as whitespace.
_NEUTRAL = 0x20


def _glyph_font(doc, points):
    builder = FontBuilder(1000, isTTF=True)
    glyphs = ['.notdef', 'box']
    builder.setupGlyphOrder(glyphs)
    builder.setupCharacterMap({point: 'box' for point in points})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 1000))
    pen.lineTo((1000, 1000))
    pen.lineTo((1000, 0))
    pen.closePath()
    builder.setupGlyf({'.notdef': TTGlyphPen(None).glyph(), 'box': pen.glyph()})
    builder.setupHorizontalMetrics({name: (1000, 0) for name in glyphs})
    builder.setupHorizontalHeader(ascent=1000, descent=-200)
    builder.setupNameTable({'familyName': 'Zero Results', 'styleName': 'Regular',
                            'psName': 'ZeroResults'})
    builder.setupOS2(sTypoAscender=1000, sTypoDescender=-200, usWinAscent=1000, usWinDescent=200)
    builder.setupPost()
    data = BytesIO()
    builder.save(data)
    font_data = doc.make_stream(data.getvalue(), Length1=len(data.getvalue()))
    name = pdf.Name('/ZeroResults')
    descriptor = doc.make_indirect(pdf.Dictionary(
        Type=pdf.Name.FontDescriptor, FontName=name, Flags=4, FontBBox=[0, -200, 1000, 1000],
        ItalicAngle=0, Ascent=1000, Descent=-200, CapHeight=1000, StemV=80, FontFile2=font_data,
    ))
    # BMP characters keep their numeric CIDs. Non-BMP characters use spare CIDs.
    codes = {point: point for point in points if point <= 0xffff}
    spare = (cid for cid in range(0xe000, 0x10000) if cid not in points)
    codes.update((point, next(spare)) for point in sorted(points) if point > 0xffff)
    descendant = doc.make_indirect(pdf.Dictionary(
        Type=pdf.Name.Font, Subtype=pdf.Name.CIDFontType2, BaseFont=name,
        CIDSystemInfo=pdf.Dictionary(Registry='Adobe', Ordering='Identity', Supplement=0),
        FontDescriptor=descriptor, DW=1000,
        CIDToGIDMap=doc.make_stream(b'\x00\x01' * (max(codes) + 1)),
    ))
    entries = [f'<{cid:04X}> <{chr(point).encode("utf-16-be").hex().upper()}>\n'
               for point, cid in sorted(codes.items())]
    mapping = ''.join(f'{len(entries[i:i+100])} beginbfchar\n' +
                      ''.join(entries[i:i+100]) + 'endbfchar\n'
                      for i in range(0, len(entries), 100))
    font = doc.make_indirect(pdf.Dictionary(
        Type=pdf.Name.Font, Subtype=pdf.Name.Type0, BaseFont=name,
        Encoding=pdf.Name('/Identity-H'), DescendantFonts=[descendant],
        ToUnicode=doc.make_stream(_cmap(2, mapping)),
    ))
    return font, codes


def _font_names(font):
    descendant = font.DescendantFonts[0] if '/DescendantFonts' in font else font
    descriptor = descendant.get('/FontDescriptor', {})
    return tuple(str(name).lstrip('/') for name in (
        font.get('/BaseFont', ''), descendant.get('/BaseFont', ''),
        descriptor.get('/FontName', ''),
    ))


def _embedded_legacy_name(font):
    program = _descendant(font).get('/FontDescriptor', {}).get('/FontFile2')
    if program is not None:
        try:
            with TTFont(BytesIO(program.read_bytes()), lazy=True) as ttf:
                names = ttf['name'] if 'name' in ttf else None
                candidates = (names.getDebugName(i) for i in (6, 4, 1)) if names else ()
                return next((name for name in candidates if name and is_legacy_font(name)), None)
        except (TTLibError, KeyError, ValueError, pdf.PdfError):
            pass
    return None


def _font_aliases(doc):
    aliases = {}
    for font in doc.objects:
        if not isinstance(font, pdf.Dictionary) or font.get('/Type') != pdf.Name.Font:
            continue
        names = _font_names(font)
        alias = next((name for name in names if is_legacy_font(name)), None)
        alias = alias or _embedded_legacy_name(font)
        if alias:
            for name in names:
                if name:
                    aliases[name] = alias
                    aliases[_without_subset(name)] = alias
    return aliases


@contextmanager
def _extraction_source(doc, path):
    # Some producers reuse generic Type0 names for unrelated embedded fonts
    # on different pages. Disambiguate legacy subsets in the scratch copy.
    groups = defaultdict(list)
    for font in doc.objects:
        if (isinstance(font, pdf.Dictionary) and font.get('/Type') == pdf.Name.Font
                and font.get('/Subtype') == pdf.Name.Type0 and '/BaseFont' in font):
            groups[str(font.BaseFont)].append(font)
    changes = []
    try:
        for base, fonts in groups.items():
            if len(fonts) < 2 or is_legacy_font(base):
                continue
            legacy = [font for font in fonts if _embedded_legacy_name(font)]
            if not legacy or len(legacy) == len(fonts):
                continue
            for font in legacy:
                name = pdf.Name(f'{base}-ZR{font.objgen[0]}')
                descendant = _descendant(font)
                descriptor = descendant.FontDescriptor
                for obj, key in ((font, '/BaseFont'), (descendant, '/BaseFont'),
                                 (descriptor, '/FontName')):
                    if key in obj:
                        changes.append((obj, key, obj[key]))
                        obj[key] = name
        if changes:
            output = BytesIO()
            doc.save(output, fix_metadata_version=False)
            path = output.getvalue()
        yield path
    finally:
        for obj, key, value in reversed(changes):
            obj[key] = value


def _used_fonts(container, resources, ancestors=()):
    fonts = resources.get('/Font', {})
    objects = resources.get('/XObject', {})
    seen = set()
    for operands, operator in pdf.parse_content_stream(container, 'Tf Do'):
        if not operands:
            continue
        name = str(operands[0])
        if str(operator) == 'Tf':
            if name in seen:
                continue
            seen.add(name)
            font = fonts.get(name)
            if font is not None:
                yield font
        else:
            form = objects.get(name)
            if form is not None and form.get('/Subtype') == pdf.Name.Form and form.objgen not in ancestors:
                yield from _used_fonts(form, form.get('/Resources', resources), (*ancestors, form.objgen))


def _descendant(font):
    return font.DescendantFonts[0] if '/DescendantFonts' in font else font


def _unicode_entries(stream):
    """Read the bfchar and bfrange entries of an embedded ToUnicode CMap."""
    entries = {}
    program = re.sub(rb'%[^\r\n]*', b'', stream.read_bytes())
    token_pattern = rb'<([0-9a-fA-F\s]+)>|(\[|\])'
    for kind, block in re.findall(rb'begin(bfchar|bfrange)(.*?)end\1', program, re.S):
        tokens = iter(re.findall(token_pattern, block))
        for first, _ in tokens:
            first = bytes.fromhex(first.decode('ascii'))
            value, delimiter = next(tokens, (b'', b''))
            start = int.from_bytes(first)
            if kind == b'bfchar':
                entries[first] = bytes.fromhex(value.decode('ascii'))
                continue
            end = int.from_bytes(bytes.fromhex(value.decode('ascii')))
            value, delimiter = next(tokens, (b'', b''))
            if delimiter == b'[':
                for cid, (value, delimiter) in enumerate(tokens, start):
                    if delimiter == b']':
                        break
                    entries[cid.to_bytes(len(first))] = bytes.fromhex(value.decode('ascii'))
            else:
                value = bytes.fromhex(value.decode('ascii'))
                initial = int.from_bytes(value)
                stop = min(end + 1, start + 256 ** len(value) - initial)
                for cid in range(start, stop):
                    entries[cid.to_bytes(len(first))] = (initial + cid - start).to_bytes(len(value))
    return entries


def _entries_map(width, entries):
    rows = [f'<{code.hex()}> <{value.hex()}>\n' for code, value in sorted(entries.items())]
    return _cmap(width, ''.join(
        f'{len(rows[start:start+100])} beginbfchar\n'
        + ''.join(rows[start:start+100]) + 'endbfchar\n'
        for start in range(0, len(rows), 100)
    ))


def _legacy_char(code):
    if 0xf000 <= code <= 0xf0ff:
        code -= 0xf000
    if 0x80 <= code <= 0x9f:
        try:
            return bytes([code]).decode('cp1252')
        except UnicodeDecodeError:
            return None
    if 0 < code < 0xd800 or 0xe000 <= code <= 0x10ffff:
        return chr(code)
    return None


def _glyph_id(cid, mapping):
    if mapping is not None:
        offset = 2 * cid
        return int.from_bytes(mapping[offset:offset+2]) if offset + 2 <= len(mapping) else 0
    return cid


@dataclass
class _FontOutlines:
    family: str
    codes: dict
    glyphs: dict


def _cff_outlines(program, family, entries, cid_keyed):
    embedded = CFFFontSet()
    embedded.decompile(BytesIO(program.read_bytes()), None)
    top = embedded[embedded.fontNames[0]]
    xx, xy, yx, yy, dx, dy = top.FontMatrix
    matrix = np.array([[xx, xy], [yx, yy]]) * 1000
    offset = np.array([dx, dy]) * 1000
    codes = {}
    glyphs = {}
    for gid, name in enumerate(top.charset):
        if name == '.notdef':
            continue
        cid = int(name[3:]) if cid_keyed else gid
        pen = RecordingPen()
        top.CharStrings[name].draw(pen)
        points = [point for _, operands in pen.value for point in operands]
        if points:
            signature = tuple((operator, len(operands)) for operator, operands in pen.value)
            glyphs[cid] = (signature, np.array(points) @ matrix + offset)
        value = entries.get(cid.to_bytes(2), b'')
        char = (_legacy_char(int.from_bytes(value)) if len(value) == 2 else None) if cid_keyed else agl.toUnicode(name)
        if char:
            codes[cid] = {char}
    return _FontOutlines(family, codes, glyphs)


def _embedded_outlines(font, family, entries):
    descendant = _descendant(font)
    descriptor = descendant.get('/FontDescriptor', {})
    program = descriptor.get('/FontFile2')
    try:
        if program is None:
            cff = descriptor.get('/FontFile3')
            if cff is not None and cff.get('/Subtype') in (pdf.Name('/CIDFontType0C'), pdf.Name('/Type1C')):
                return _cff_outlines(cff, family, entries, cff.Subtype == pdf.Name('/CIDFontType0C'))
            return _FontOutlines(family, {}, {})
        with TTFont(BytesIO(program.read_bytes())) as embedded:
            glyphs = {}
            codes = {}
            glyf = embedded['glyf']
            scale = 1000 / embedded['head'].unitsPerEm
            for gid, name in enumerate(embedded.getGlyphOrder()):
                if gid == 0:
                    continue
                points, endpoints, flags = glyf[name].getCoordinates(glyf)
                if points:
                    glyphs[gid] = ((tuple(endpoints), tuple(flag & 1 for flag in flags)),
                                   np.array(points) * scale)
            tables = embedded['cmap'].tables if 'cmap' in embedded else []
            preferred = [table for table in tables if table.isUnicode()
                         or (table.platformID, table.platEncID) == (3, 0)]
            tables = preferred or [table for table in tables if
                                   (table.platformID, table.platEncID) == (1, 0)]
            custom = (font.Subtype == pdf.Name.TrueType and entries
                      and font.get('/Encoding') != pdf.Name.WinAnsiEncoding)
            if custom and isinstance(font.get('/Encoding'), pdf.Dictionary):
                differences = font.Encoding.get('/Differences', [])
                names = {}
                for item in differences:
                    if isinstance(item, int):
                        code = item
                    else:
                        names[code] = str(item).lstrip('/')
                        code += 1
            else:
                names = {}
            for table in tables:
                for code, name in table.cmap.items():
                    gid = embedded.getGlyphID(name)
                    if custom:
                        key = (code & 0xff).to_bytes(1)
                        value = entries.get(key, b'')
                        if key[0] in names and names[key[0]] in glyf:
                            gid = embedded.getGlyphID(names[key[0]])
                        char = _legacy_char(int.from_bytes(value)) if len(value) == 2 else None
                    else:
                        char = _legacy_char(code)
                    if gid and char is not None:
                        codes.setdefault(gid, set()).add(char)
            if font.Subtype == pdf.Name.Type0:
                stream = descendant.get('/CIDToGIDMap')
                mapping = stream.read_bytes() if isinstance(stream, pdf.Stream) else None
                for cid, value in entries.items():
                    char = _legacy_char(int.from_bytes(value)) if len(value) == 2 else None
                    gid = _glyph_id(int.from_bytes(cid), mapping)
                    if gid and char and char in CURLY_QUOTES + "'\"":
                        codes.setdefault(gid, set()).add(char)
            return _FontOutlines(family, codes, glyphs)
    except (TTLibError, KeyError, ValueError, IndexError, pdf.PdfError):
        return _FontOutlines(family, {}, {})


def _outline_error(left, right):
    if left[0] == right[0]:
        return float(np.max(np.abs(left[1] - right[1])))
    return float('inf')


_OUTLINE_TOLERANCE = 3  # Font units at 1000 units per em.
_UNKNOWN_GLYPH = '\ufffd'
_UNMATCHED_QUOTE = '\ue10c'
_QUOTE_MARKERS = {
    (char, replacement): chr(0xe100 + 3 * index + choice)
    for index, char in enumerate(CURLY_QUOTES)
    for choice, replacement in enumerate(("'", '"', None))
}
_MARKER_QUOTES = {marker: pair for pair, marker in _QUOTE_MARKERS.items()}


def _quote_map(outlines, peers):
    straight = {
        char: _shapes_for(outlines, char) or [shape for peer in peers
                                            for shape in _shapes_for(peer, char)]
        for char in "'\""
    }
    decisions = {}
    for char in CURLY_QUOTES:
        shapes = _shapes_for(outlines, char)
        matches = {}
        for candidate, refs in straight.items():
            error = min((_outline_error(shape, ref) for shape in shapes for ref in refs),
                        default=float('inf'))
            if error <= _OUTLINE_TOLERANCE:
                matches[candidate] = error
        if len(matches) == 1:
            candidate, error = next(iter(matches.items()))
            decisions[char] = candidate, error, 'outlines'
        elif not matches and not all(straight.values()):
            candidate, error = quote_shape(shapes)
            decisions[char] = ((candidate, error, 'bitmap') if not straight.get(candidate)
                               else (None, None, None))
        else:
            decisions[char] = (None, None, None)
    return decisions


def _recover_codes(font, outlines, peers, decisions):
    descendant = _descendant(font)
    stream = descendant.get('/CIDToGIDMap')
    mapping = stream.read_bytes() if isinstance(stream, pdf.Stream) else None
    references = {}
    for peer in peers:
        peer_decisions = decisions if peer is outlines else _quote_map(peer, peers)
        for gid, shape in peer.glyphs.items():
            if gid in peer.codes:
                codes = {peer_decisions.get(char, (char, None))[0] or char
                         for char in peer.codes[gid]}
                references.setdefault(shape[0], []).append((shape, codes))
    recovered = {}
    gids = range(len(mapping) // 2) if mapping is not None else outlines.codes.keys() | outlines.glyphs.keys()
    for cid in gids:
        gid = _glyph_id(cid, mapping)
        candidates = outlines.codes.get(gid)
        if not candidates and gid in outlines.glyphs:
            shape = outlines.glyphs[gid]
            candidates = {char for other, codes in references.get(shape[0], ())
                          if _outline_error(shape, other) <= _OUTLINE_TOLERANCE
                          for char in codes}
        if candidates:
            canonical = {decisions.get(char, (char, None))[0] or char for char in candidates}
            if len(canonical) == 1:
                recovered[cid] = next(iter(canonical))
    return recovered


def _verified_del(font, cid, outlines, peers):
    if font.Subtype == pdf.Name.Type0:
        stream = _descendant(font).get('/CIDToGIDMap')
        mapping = stream.read_bytes() if isinstance(stream, pdf.Stream) else None
        gids = [_glyph_id(int.from_bytes(cid), mapping)]
    else:
        if font.get('/Encoding') == pdf.Name.WinAnsiEncoding and cid == b'\x7f':
            # WinAnsi assigns this byte to the bullet glyph.
            char = '•'
        else:
            char = '\x7f'
        gids = [gid for gid, chars in outlines.codes.items() if char in chars]
        if len(gids) != 1:
            return False
    references = [
        peer.glyphs[gid]
        for peer in peers
        for gid, chars in peer.codes.items()
        if gid in peer.glyphs and chars.intersection('‚W')
    ]
    return any(
        _outline_error(outlines.glyphs[gid], shape) <= _OUTLINE_TOLERANCE
        for gid in gids if gid in outlines.glyphs
        for shape in references
    )


_SHORT_EVIDENCE = set('ds dk ij ls dh fd bl'.split())
_WORD_EVIDENCE = set('esa gS dks vkSj ugha fd;k fy, rFkk }kjk Hkh ,oa pkfg, djus gSa Fkk'.split())
_ENGLISH = set(('a an and are as at be been by can for from had has have he in is it its may '
                'of on or shall should that the their them these they this to was were will with '
                'you your not which who all any also but if into no such than then there upon').split())


def _without_subset(name):
    return re.sub(r'^[A-Z]{6}\+', '', name)


def _devanagari(text):
    return any('\u0900' <= char <= '\u097f' and char.isalpha() for char in text)


def _clean_finding(pages):
    words = [word.text for page in pages for word in page]
    if not words:
        return 'This looks like a scan. There is no stored text to repair.'
    if any(map(_devanagari, words)):
        return 'The Hindi in this file is already stored correctly. Nothing was changed.'
    return ("No old Hindi font that this tool knows was found. Nothing was changed. "
            "If the page shows Hindi, its font isn't supported yet.")


def _word_evidence(words):
    strong = words.keys() & _WORD_EVIDENCE
    hits = strong | (words.keys() & _SHORT_EVIDENCE if len(strong) >= 2 else set())
    letters = sum(n for word, n in words.items() if sum(map(str.isalpha, word)) >= 2)
    share = sum(words[word] for word in hits) / max(letters, 1)
    ordinary = sum(n for word, n in words.items() if word not in hits and (
        _devanagari(word) or not any(map(str.isalpha, word))
        or word.strip('.,:;()').lower() in _ENGLISH
        or re.fullmatch(r'[a-z]*[aeiou][a-z]*', word.strip('.,:;()'))
    ))
    return len(hits), len(strong), share, 2 * ordinary > words.total()


def _shapes_for(outlines, char):
    return [outlines.glyphs[gid] for gid, chars in outlines.codes.items()
            if char in chars and gid in outlines.glyphs]


def _has_legacy_k(outlines):
    shapes = _shapes_for(outlines, 'k')
    # A short diagonal at the foot is fine. A Latin k has long diagonal arms.
    for signature, points in shapes:
        width, height = np.ptp(points, axis=0)
        if isinstance(signature[0][0], str):
            contours = np.split(points, np.cumsum([count for _, count in signature])[:-1])
            edges = [point[0] - prev[-1] for prev, point, (operator, _) in
                     zip(contours, contours[1:], signature[1:]) if operator == 'lineTo']
        else:
            endpoints, flags = signature
            edges = [points[i] - points[i-1] for i in range(1, len(points))
                     if i-1 not in endpoints and flags[i-1] and flags[i]]
        if width >= height * .55 or any(min(abs(dx), abs(dy)) > height * .15 for dx, dy in edges):
            return False
    return True if shapes else None


def _classify_fonts(doc, aliases, pages):
    stored = defaultdict(Counter)
    for page in pages:
        for word in page:
            stored[word.font][word.text] += 1
    fonts = {}
    for page in doc.pages:
        for font in _used_fonts(page, page.obj.get('/Resources', {})):
            fonts[font.objgen if font.is_indirect else id(font)] = font

    selected, names, evidence, candidates, peers = {}, set(), [], [], []
    for key, font in fonts.items():
        base = next(filter(None, _font_names(font)), '')
        lookup = {aliases.get(name, name) for original in _font_names(font)
                  if original for name in (original, _without_subset(original))}
        words = sum((stored[name] for name in lookup), Counter())
        distinct, strong, share, ordinary = _word_evidence(words)
        method = 'name' if any(map(is_legacy_font, lookup)) else None
        stream = font.get('/ToUnicode')
        outlines = _embedded_outlines(font, '', _unicode_entries(stream) if stream is not None else {})
        bar = _has_legacy_k(outlines)
        if not method and distinct >= 4 and share >= .05 and not ordinary and bar is not False:
            method = 'words'
        row = dict(font=base, object=font.objgen[0] or None, words=words.total(),
                   distinct=distinct, strong=strong,
                   share=round(share, 4), ordinary_majority=ordinary, k_bar=bar, method=method)
        evidence.append(row)
        if method and words:
            selected[key] = font
            names.update(lookup)
            peers.append(outlines)
        elif words and not ordinary and bar is not False and words.total() <= 30:
            candidates.append((key, lookup, row, outlines, set(''.join(words))))

    for key, lookup, row, outlines, used in candidates:
        if any(sum(any(_outline_error(a, b) <= _OUTLINE_TOLERANCE
                       for a in _shapes_for(outlines, char) for b in _shapes_for(peer, char))
                   for char in used if char.isascii() and char.isalpha()) >= 5 for peer in peers):
            row['method'] = 'shapes'
            selected[key] = fonts[key]
            names.update(lookup)
    return selected, names, evidence


def _extraction_pdf(doc, fonts, aliases, legacy_names, evidence):
    """Give PDFium recoverable codes without changing the source or output fonts."""
    records = []
    by_family = {}
    used_indirect = {font.objgen for font in fonts.values() if font.is_indirect}
    other_fonts = (
        font for font in doc.objects
        if isinstance(font, pdf.Dictionary) and font.get('/Type') == pdf.Name.Font
        and font.get('/Subtype') in (pdf.Name.Type0, pdf.Name.TrueType)
        and font.objgen not in used_indirect
    )
    for font in (*fonts.values(), *other_fonts):
        names = [aliases.get(name, name) for base in _font_names(font)
                 for name in (base, _without_subset(base))]
        name = next((name for name in names if is_legacy_font(name) or name in legacy_names), '')
        if not name:
            continue
        width = 2 if font.Subtype == pdf.Name.Type0 else 1
        stream = font.get('/ToUnicode')
        entries = _unicode_entries(stream) if stream is not None else {}
        outlines = _embedded_outlines(font, legacy_family(name), entries)
        if not font.is_indirect or font.objgen in used_indirect:
            records.append((font, name, width, entries, outlines))
        by_family.setdefault(outlines.family or _without_subset(name), []).append(outlines)
    original_maps = []
    for font, name, width, entries, outlines in records:
        peers = by_family[outlines.family or _without_subset(name)]
        decisions = _quote_map(outlines, peers)
        for char, (straight, error, method) in decisions.items():
            if straight is not None:
                score = {'outline_error' if method == 'outlines' else 'pixels_different': error}
                evidence.append(dict(font=_font_names(font)[0], curly=char, straight=straight,
                                     method=method, default=quote_defaults(name).get(char), **score))
        stream = font.get('/ToUnicode')
        recover = width == 2 and font.get('/Encoding') == pdf.Name('/Identity-H') and not entries
        if recover:
            codes = _recover_codes(font, outlines, peers, decisions)
            unknown = _UNKNOWN_GLYPH.encode('utf-16-be')
            entries = {
                cid.to_bytes(2): codes[cid].encode('utf-16-be') if cid in codes else unknown
                for cid in range(65536)
            }
        elif stream is None and width == 1 and font.get('/Encoding') == pdf.Name.WinAnsiEncoding:
            entries = {
                bytes([code]): char.encode('utf-16-be') for code in range(256)
                if (char := _legacy_char(code)) is not None and (char in decisions or char == '\x7f')
            }
        else:
            entries = dict(entries)
        changed = recover or (stream is None and bool(entries))
        for cid, value in entries.items():
            char = _legacy_char(int.from_bytes(value)) if len(value) == 2 else None
            if char == '\x7f' and _verified_del(font, cid, outlines, peers):
                entries[cid] = VERIFIED_DEL.encode('utf-16-be')
                changed = True
            elif char in decisions:
                entries[cid] = _QUOTE_MARKERS[char, decisions[char][0]].encode('utf-16-be')
                changed = True
        if changed:
            original_maps.append((font, stream))
            font.ToUnicode = doc.make_stream(_entries_map(width, entries))
    if not original_maps:
        return None
    output = BytesIO()
    try:
        doc.save(output, fix_metadata_version=False)
    finally:
        for font, stream in original_maps:
            if stream is None:
                del font['/ToUnicode']
            else:
                font.ToUnicode = stream
    return output.getvalue()


def _decode_word(word):
    stored = []
    normalized = []
    for char in word.text:
        original, straight = _MARKER_QUOTES.get(char, (char, char))
        stored.append('\x7f' if original == VERIFIED_DEL else original)
        normalized.append(straight if straight is not None else _UNMATCHED_QUOTE)
    for index in word.mark_swaps:
        normalized[index - 1], normalized[index] = normalized[index], normalized[index - 1]
    result, doubtful, unknown = decode_legacy(''.join(normalized), word.font)
    reasons = []
    original_unknown = set(unknown)
    if _UNKNOWN_GLYPH in unknown:
        reasons.append('Unidentified glyph code')
    if _UNMATCHED_QUOTE in unknown:
        reasons.append('Curly glyph has no unique straight-outline match')
        unknown.remove(_UNMATCHED_QUOTE)
        unknown.extend(sorted({pair[0] for char in word.text
                               if (pair := _MARKER_QUOTES.get(char)) and pair[1] is None}))
    if any(char not in (_UNKNOWN_GLYPH, _UNMATCHED_QUOTE) for char in original_unknown):
        reasons.append('Unsupported legacy character')
    return ''.join(stored), result, doubtful, unknown, '. '.join(reasons)


def _overlay(page, font, codes, words):
    resources = pdf.Dictionary(page.obj.get('/Resources', pdf.Dictionary()))
    fonts = pdf.Dictionary(resources.get('/Font', pdf.Dictionary()))
    label = '/ZR'
    while label in fonts:
        label += 'R'
    fonts[label] = font
    resources.Font = fonts
    page.Resources = resources
    commands = ['q BT 3 Tr']
    for index, (word, result) in enumerate(words):
        left, bottom, right, top = word.span
        size = max(top - bottom, .01)
        c, s = cos(word.angle), sin(word.angle)
        x, y = left*c-bottom*s, left*s+bottom*c
        text = ''.join(f'{codes[ord(char)]:04X}' for char in result)
        width = max(right-left, .01)
        spacing = ''
        if index + 1 < len(words):
            following = words[index + 1][0]
            if word.line == following.line:
                gap = max(following.span[0] - right, .01)
                adjustment = 1000 * (1 - gap * len(result) / width)
                spacing = f' {adjustment:.6f} <0020>'
        commands.append(f'{label} {size:.6f} Tf {100*width/(size*len(result)):.6f} Tz '
                        f'{c:.8f} {s:.8f} {-s:.8f} {c:.8f} {x:.6f} {y:.6f} Tm '
                        f'[<{text}>{spacing}] TJ')
    commands.append('ET Q')
    page.contents_add(b'q\n', prepend=True)
    page.contents_add(('Q\n' + '\n'.join(commands) + '\n').encode('ascii'))


def render_scale(page, dpi, max_pixels=12_000_000):
    width, height = page.get_size()
    scale = dpi / 72
    if ceil(width * scale) * ceil(height * scale) <= max_pixels:
        return scale
    # Round both dimensions up, as PDFium does when allocating the bitmap.
    low, high = 0, scale
    for _ in range(40):
        middle = (low + high) / 2
        if ceil(width * middle) * ceil(height * middle) <= max_pixels:
            low = middle
        else:
            high = middle
    return low


def same_pixels(a, b, dpi=150, *, capped=False):
    with closing(pdfium.PdfDocument(a)) as left, closing(pdfium.PdfDocument(b)) as right:
        if len(left) != len(right):
            raise ValueError('Page counts differ')
        left.init_forms()
        right.init_forms()
        counts = []
        for i in range(len(left)):
            with closing(left[i]) as pa, closing(right[i]) as pb:
                scale = render_scale(pa, dpi) if capped else dpi / 72
                with closing(pa.render(scale=scale)) as ra, closing(pb.render(scale=scale)) as rb:
                    aa, bb = ra.to_numpy(), rb.to_numpy()
                    if aa.shape != bb.shape:
                        raise ValueError(f'Page {i + 1} render dimensions differ')
                    counts.append(int(np.count_nonzero(np.any(aa != bb, axis=-1))))
        return counts


class SignedPDFError(ValueError):
    def __init__(self, report):
        super().__init__(report['signature'] + '. Use --force to proceed.')
        self.report = report


def repair(src, dst, *, force=False):
    start = perf_counter()
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError('The output would overwrite the input')
    try:
        doc = pdf.open(src)
    except pdf.PasswordError as exc:
        raise ValueError('The PDF requires a user password') from exc
    with doc:
        signed = any(isinstance(obj, pdf.Dictionary) and '/ByteRange' in obj
                     and '/Contents' in obj for obj in doc.objects)
        report = dict(pages=len(doc.pages), fonts_repaired=0, words_repaired=0,
                      doubtful_words=[], words_unrepaired=0, unrepaired_words=[],
                      quote_evidence=[], pixels_differing=[0] * len(doc.pages))
        if signed:
            report['signature'] = 'Repairing breaks the digital signature'
            if not force:
                report.update(seconds=perf_counter()-start, status='Signed PDF. No output written.')
                raise SignedPDFError(report)
        with _extraction_source(doc, src) as source:
            aliases = _font_aliases(doc)
            with closing(pdfium.PdfDocument(source)) as original:
                pages = [_page_words(original, i, aliases) for i in range(len(original))]
            fonts, legacy_names, report['font_evidence'] = _classify_fonts(doc, aliases, pages)
            if not fonts:
                report.update(seconds=perf_counter()-start, status='No legacy fonts found. No output written.',
                              finding=_clean_finding(pages))
                return report

            words = {}
            points = {32}
            kept_words = 0
            extraction = _extraction_pdf(doc, fonts, aliases, legacy_names, report['quote_evidence'])
            with closing(pdfium.PdfDocument(extraction if extraction is not None else source)) as original:
                for i in range(len(pages)):
                    words[i] = []
                    for word in _page_words(original, i, aliases, legacy_names):
                        if word.legacy:
                            stored, result, doubtful, unknown, reason = _decode_word(word)
                            if unknown:
                                report['unrepaired_words'].append(dict(
                                    page=i+1, stored_text=stored, reason=reason,
                                    unknown_characters=unknown, box=word.box))
                                # Neutralising the font hides its old text, so write that text back.
                                kept = ''.join(char for char in stored if char.isprintable() and char != _UNKNOWN_GLYPH)
                                if kept.strip():
                                    words[i].append((word, kept))
                                    points.update(map(ord, kept))
                                    kept_words += 1
                                continue
                            words[i].append((word, result))
                            points.update(map(ord, result))
                            if doubtful:
                                reason = 'Invalid Hindi mark order' if invalid_hindi(result) else ''
                                report['doubtful_words'].append(dict(
                                    page=i+1, stored_text=stored, result=result, box=word.box,
                                    reason=reason))
        report['words_repaired'] = sum(map(len, words.values())) - kept_words
        report['words_unrepaired'] = len(report['unrepaired_words'])
        report['fonts_repaired'] = len(fonts)
        font, codes = _glyph_font(doc, points)
        cmaps = {}
        for original_font in fonts.values():
            width = 2 if original_font.Subtype == pdf.Name.Type0 else 1
            if width not in cmaps:
                cmaps[width] = doc.make_stream(_neutral_map(width, _NEUTRAL))
            original_font.ToUnicode = cmaps[width]
        for i, pairs in words.items():
            _overlay(doc.pages[i], font, codes, pairs)

        with NamedTemporaryFile(dir=dst.parent, suffix='.pdf', delete=False) as temp:
            temp_path = Path(temp.name)
        try:
            doc.save(temp_path, fix_metadata_version=False, encryption=doc.is_encrypted)
            report['pixels_differing'] = same_pixels(src, temp_path)
            if any(report['pixels_differing']):
                report['status'] = 'Pixels differ. No output written.'
            else:
                os.replace(temp_path, dst)
                report['status'] = 'Repaired'
        finally:
            temp_path.unlink(missing_ok=True)
    report['seconds'] = perf_counter()-start
    return report


def find(path, text):
    query = unicodedata.normalize('NFC', text)
    if not query.strip():
        raise ValueError('Search text must be nonempty')
    matches = 0
    with closing(pdfium.PdfDocument(path)) as doc:
        for page in doc:
            with closing(page), closing(page.get_textpage()) as tp, closing(tp.search(query)) as search:
                while search.get_next() is not None:
                    matches += 1
    return matches
