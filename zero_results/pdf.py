from contextlib import closing
from ctypes import byref, c_double, create_string_buffer
from dataclasses import dataclass
from io import BytesIO
from math import atan2, cos, hypot, sin
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
import os
import unicodedata

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, TTLibError
from fontTools.pens.ttGlyphPen import TTGlyphPen
import numpy as np
import pikepdf as pdf
import pypdfium2 as pdfium
from pypdfium2 import raw

from .legacy import is_legacy_font, to_unicode


@dataclass
class Word:
    text: str
    font: str
    legacy: bool
    box: tuple
    line: int
    angle: float
    span: tuple


def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _project(box, c, s):
    points = [(x*c+y*s, -x*s+y*c) for x in box[::2] for y in box[1::2]]
    u, v = zip(*points)
    return min(u), min(v), max(u), max(v)


def _read_page(page, aliases):
    lines = {}
    with closing(page.get_textpage()) as tp:
        for i in range(raw.FPDFText_CountChars(tp)):
            if raw.FPDFText_IsGenerated(tp, i):
                continue
            code = raw.FPDFText_GetUnicode(tp, i)
            if not 0 < code <= 0x10ffff:
                continue
            char = chr(code)
            length = raw.FPDFText_GetFontInfo(tp, i, None, 0, None)
            if not length:
                continue
            name = create_string_buffer(length)
            raw.FPDFText_GetFontInfo(tp, i, name, length, None)
            font = name.value.decode('utf-8', 'replace')
            font = aliases.get(font, font)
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
            line[3].append((advance, (matrix.e, matrix.f, font), char, font, size, box, span))

    words = []
    for line_no, (_, angle, _, chars) in enumerate(sorted(
        (line for group in lines.values() for line in group), key=lambda line: line[2]
    )):
        current = None
        runs = []
        for char in chars:
            if not runs or runs[-1][-1][1] != char[1]:
                runs.append([])
            runs[-1].append(char)
        runs.sort(key=lambda run: min(ch[0] for ch in run))
        for _, _, char, font, size, box, span in (ch for run in runs for ch in run):
            if char.isspace():
                current = None
                continue
            legacy = is_legacy_font(font)
            gap = span[0] - current.span[2] if current else 0
            if current is None or legacy != current.legacy or gap > size * .25:
                current = Word(char, font, legacy, box, line_no, angle, span)
                words.append(current)
            else:
                current.text += char
                current.box = _union(current.box, box)
                current.span = _union(current.span, span)
    return words


def read_words(path):
    with pdf.open(path) as structure:
        aliases = _font_aliases(structure)
    with closing(pdfium.PdfDocument(path)) as doc:
        return [_page_words(doc, i, aliases) for i in range(len(doc))]


def _page_words(doc, i, aliases):
    with closing(doc[i]) as page:
        return _read_page(page, aliases)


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
    glyphs = ['.notdef', 'empty']
    builder.setupGlyphOrder(glyphs)
    builder.setupCharacterMap({point: 'empty' for point in points})
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in glyphs})
    builder.setupHorizontalMetrics({name: (1000, 0) for name in glyphs})
    builder.setupHorizontalHeader(ascent=1000, descent=0)
    builder.setupNameTable({'familyName': 'Zero Results', 'styleName': 'Regular',
                            'psName': 'ZeroResults'})
    builder.setupOS2(sTypoAscender=1000, sTypoDescender=0, usWinAscent=1000)
    builder.setupPost()
    data = BytesIO()
    builder.save(data)
    font_data = doc.make_stream(data.getvalue(), Length1=len(data.getvalue()))
    name = pdf.Name('/ZeroResults')
    descriptor = doc.make_indirect(pdf.Dictionary(
        Type=pdf.Name.FontDescriptor, FontName=name, Flags=4, FontBBox=[0, 0, 1000, 1000],
        ItalicAngle=0, Ascent=1000, Descent=0, CapHeight=1000, StemV=80, FontFile2=font_data,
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


def _font_aliases(doc):
    aliases = {}
    for font in doc.objects:
        if not isinstance(font, pdf.Dictionary) or font.get('/Type') != pdf.Name.Font:
            continue
        names = _font_names(font)
        if any(map(is_legacy_font, names)):
            alias = next(name for name in names if is_legacy_font(name))
        else:
            descendant = font.DescendantFonts[0] if '/DescendantFonts' in font else font
            program = descendant.get('/FontDescriptor', {}).get('/FontFile2')
            if program is None:
                continue
            try:
                with TTFont(BytesIO(program.read_bytes()), lazy=True) as ttf:
                    names_table = ttf['name'] if 'name' in ttf else None
                    candidates = (names_table.getDebugName(i) for i in (6, 4, 1)) if names_table else ()
                    alias = next((name for name in candidates if name and is_legacy_font(name)), None)
            except (TTLibError, KeyError, ValueError, pdf.PdfError):
                continue
        if alias:
            for name in names:
                if name:
                    aliases[name] = alias
    return aliases


def _used_fonts(container, resources, aliases, ancestors=()):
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
            if font is not None and any(is_legacy_font(aliases.get(n, n)) for n in _font_names(font)):
                yield font
        else:
            form = objects.get(name)
            if form is not None and form.get('/Subtype') == pdf.Name.Form and form.objgen not in ancestors:
                yield from _used_fonts(form, form.get('/Resources', resources), aliases, (*ancestors, form.objgen))


def _overlay(page, font, codes, words):
    resources = pdf.Dictionary(page.Resources)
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


def same_pixels(a, b, dpi=150):
    with closing(pdfium.PdfDocument(a)) as left, closing(pdfium.PdfDocument(b)) as right:
        if len(left) != len(right):
            raise ValueError('Page counts differ')
        left.init_forms()
        right.init_forms()
        counts = []
        for i in range(len(left)):
            with closing(left[i]) as pa, closing(right[i]) as pb:
                with closing(pa.render(scale=dpi/72)) as ra, closing(pb.render(scale=dpi/72)) as rb:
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
                      doubtful_words=[], pixels_differing=[0] * len(doc.pages))
        if signed:
            report['signature'] = 'Repairing breaks the digital signature'
            if not force:
                report.update(seconds=perf_counter()-start, status='Signed PDF. No output written.')
                raise SignedPDFError(report)
        aliases = _font_aliases(doc)
        fonts = {}
        page_fonts = []
        for page in doc.pages:
            found = list(_used_fonts(page, page.obj.get('/Resources', pdf.Dictionary()), aliases))
            page_fonts.append(bool(found))
            for font in found:
                if font.is_indirect:
                    fonts[font.objgen] = font
                else:
                    fonts[id(font)] = font
        if not fonts:
            report.update(seconds=perf_counter()-start, status='No legacy fonts found. No output written.')
            return report

        words = {}
        points = {32}
        with closing(pdfium.PdfDocument(src)) as original:
            for i, found in enumerate(page_fonts):
                if not found:
                    continue
                words[i] = []
                for word in _page_words(original, i, aliases):
                    if word.legacy:
                        result, doubtful = to_unicode(word.text)
                        words[i].append((word, result))
                        points.update(map(ord, result))
                        if doubtful:
                            report['doubtful_words'].append(dict(
                                page=i+1, stored_text=word.text, result=result, box=word.box))
        report['words_repaired'] = sum(map(len, words.values()))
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
