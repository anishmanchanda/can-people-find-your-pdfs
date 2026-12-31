from contextlib import closing
import re

import pikepdf
import pypdfium2
import pytest

from test_pdf import make_pdf
from zero_results import check, pdf, respell as engine


@pytest.fixture
def wrong_map(tmp_path, monkeypatch):
    def make(*, composite=True, latin_codes=False, **options):
        source = tmp_path / 'source.pdf'
        message = 'शिक्षा सूचना Hindi 123!' if composite else 'ABCDEF JKLMN Hindi 123!'
        make_pdf(source, composite=composite, font_name='ModernHindi', custom_word=message,
                 **options)
        with pikepdf.open(source, allow_overwriting_input=True) as doc:
            page = doc.pages[0]
            page.MediaBox = page.CropBox = [0, 0, 400, 160]
            page.Contents = doc.make_stream(page.Contents.read_bytes().replace(
                b'/Eng 16 Tf 160', b'/Eng 16 Tf 300'))
            if options.get('form'):
                form = page.Resources.XObject.Form
                font = form.Resources.Font.Hin
            else:
                font = page.Resources.Font.Hin
            mapping = font.ToUnicode.read_bytes()
            if latin_codes:
                latin = dict(zip(dict.fromkeys('शिक्षा'), 'ABCDEF'))
                for char, letter in latin.items():
                    mapping = re.sub(
                        rb'(?m)^(<[0-9A-F]+>) <%04X>$' % ord(char),
                        rb'\1 <%04X>' % ord(letter), mapping)
            elif composite:
                mapping = re.sub(rb'(?m)^(<[0-9A-F]+>) <093F>$', rb'\1 <0936>', mapping)
            else:
                for glyph, char in zip('ABCDEFJKLMN', 'शशक्षासूचना', strict=True):
                    mapping = mapping.replace(f'<{ord(glyph):02X}> <{ord(glyph):04X}>'.encode(),
                                              f'<{ord(glyph):02X}> <{ord(char):04X}>'.encode())
            font.ToUnicode = doc.make_stream(mapping)
            doc.save(source)
        words = pdf.read_words(source)[0]
        wrong = 'ABCDEF' if latin_codes else 'शशक्षा'
        assert any(word.text == wrong for word in words)
        with closing(pypdfium2.PdfDocument(source)) as doc, closing(doc[0]) as page:
            boxes = {}
            for dpi in (150, 250):
                size = engine._render(page, dpi).size
                boxes[size] = [(word.text, engine._device_box(page, size, word.box)) for word in words]

        def ocr(image, folder, **options):
            for text, (left, top, right, bottom) in boxes.get(image.size, ()):
                if text == wrong:
                    yield 'शिक्षा', 98, (left, top, right - left, bottom - top)
                elif text == 'सूचना':
                    yield 'सूचि', 84, (left, top, right - left, bottom - top)

        monkeypatch.setattr(check, 'ocr', ocr)
        monkeypatch.setattr(check, 'ocr_lines', lambda images, folder: [])
        return source

    return make


@pytest.mark.parametrize('options', [{}, {'form': True}, {'rotation': 90}, {'composite': False}])
def test_respell_repairs_mapping_and_preserves_other_text(tmp_path, wrong_map, options):
    source = wrong_map(**options)
    target = tmp_path / 'repaired.pdf'
    report = engine.respell(source, target)
    assert report['words_seen'] == 2
    assert report['words_replaced'] == report['words_kept_unsure'] == 1
    assert [(r['before'], r['after']) for r in report['changes']] == [('शशक्षा', 'शिक्षा')]
    assert report['pixels_differing'] == pdf.same_pixels(source, target) == [0]
    assert report['lost'] == []
    for path, expected in ((source, 'शशक्षा'), (target, 'शिक्षा')):
        with closing(pypdfium2.PdfDocument(path)) as doc, closing(doc[0]) as page:
            with closing(page.get_textpage()) as text:
                stored = text.get_text_bounded()
        assert all(word in stored for word in (expected, 'सूचना', 'Hindi', 'English', '123!'))


def test_respell_detects_hindi_glyphs_with_latin_codes(tmp_path, wrong_map):
    source = wrong_map(latin_codes=True)
    target = tmp_path / 'repaired.pdf'
    report = engine.respell(source, target)
    assert [(r['before'], r['after']) for r in report['changes']] == [('ABCDEF', 'शिक्षा')]
    assert report['pixels_differing'] == [0]
    assert 'शिक्षा' in [word.text for word in pdf.read_words(target)[0]]


def test_third_reading_requires_geometric_and_textual_agreement(tmp_path, monkeypatch):
    from PIL import Image

    small, large, detail = [Image.new('L', (dpi, dpi)) for dpi in (150, 250, 350)]
    boxes = [(10, 10, 30, 20), (50, 10, 70, 20)]
    monkeypatch.setattr(engine, '_ocr_read', lambda image, *args: [
        (text, 91, box) for text, box in zip(
            ('शक्षा', 'सूचि') if image is small else ('शिक्षा', 'सूचना'), boxes)])
    monkeypatch.setattr(engine, '_line_readings', lambda *args: [
        ('शिक्षा', 88, boxes[0]), ('प्रश्न', 99, boxes[1])])
    assert engine._recognize(small, large, tmp_path, detail=detail) == [
        ('शिक्षा', boxes[0], True), ('सूचना', boxes[1], False)]


def test_respell_rejects_blank_page(tmp_path):
    source, target = tmp_path / 'scan.pdf', tmp_path / 'repaired.pdf'
    with pikepdf.new() as doc:
        doc.add_blank_page()
        doc.save(source)
    with pytest.raises(ValueError, match='This file has no text or pictures to repair'):
        engine.respell(source, target)
    assert not target.exists()


def test_loss_report_requires_a_searchable_trusted_word(tmp_path):
    source, target = tmp_path / 'source.pdf', tmp_path / 'output.pdf'
    make_pdf(source, legacy=False)
    with pikepdf.new() as doc:
        doc.add_blank_page()
        doc.save(target)
    with closing(pypdfium2.PdfDocument(source)) as original:
        lost = engine._lost_words(source, original, target, [{'English', 'Engl', 'En', 'Hindi'}])
    assert lost == [{'page': 1, 'word': 'Engl'}, {'page': 1, 'word': 'English'}]


def test_respell_pixel_failure_is_atomic(tmp_path, wrong_map, monkeypatch):
    source = wrong_map()
    target = tmp_path / 'repaired.pdf'
    target.write_bytes(b'previous output')
    monkeypatch.setattr(engine, 'same_pixels', lambda *args, **kwargs: [1])
    with pytest.raises(ValueError, match='Pixels differ'):
        engine.respell(source, target)
    assert target.read_bytes() == b'previous output'
    assert set(tmp_path.iterdir()) == {source, target}


def test_respell_signature_requires_force(tmp_path, wrong_map):
    source, target = wrong_map(signed=True), tmp_path / 'repaired.pdf'
    with pytest.raises(pdf.SignedPDFError):
        engine.respell(source, target)
    assert not target.exists()
    assert engine.respell(source, target, force=True)['words_replaced'] == 1


@pytest.mark.parametrize(('stored', 'picture', 'expected'), [
    ('शशक्षासूचना', [('शिक्षा', 0, 6, True), ('सूचना', 6, 11, False)],
     [('शिक्षा', True), ('सूचना', False)]),
    ('ABCDEF123Hindi', [('शिक्षा', 0, 6, True), ('123', 6, 9, True), ('Hindi', 9, 14, True)],
     [('शिक्षा', True), ('123Hindi', False)]),
    ('(शशक्षा),', [('शिक्षा', 1, 7, True)],
     [('(', False), ('शिक्षा', True), ('),', False)]),
])
def test_rewrite_at_glyph_edges(stored, picture, expected):
    bounds = (0, 0, len(stored), 10)
    word = pdf.Word(stored, 'Font', False, bounds, 0, 0, bounds)
    boxes = [(i, 0, i + 1, 10) for i in range(len(stored))]
    centers = [(i + .5, 5) for i in range(len(stored))]
    recognized = [(text, (left, 0, right, 10), trusted)
                  for text, left, right, trusted in picture]
    pieces, fonts, changes, _, unsure, _ = engine._rewrite(
        [word], [[(b, b) for b in boxes]], [centers], recognized)
    assert [(piece.text, changed) for piece, changed in pieces] == expected
    assert fonts == {'Font'}
    assert len(changes) == 1
    assert unsure == sum(not trusted for *_, trusted in picture)


def test_overlapping_readings_repair_a_word_once():
    bounds = (0, 0, 6, 10)
    word = pdf.Word('ABCDEF', 'Font', False, bounds, 0, 0, bounds)
    boxes = [(i, 0, i + 1, 10) for i in range(6)]
    centers = [(i + .5, 5) for i in range(6)]
    readings = [('शिक्षा', (0, 0, 6, 10), True), ('शिक्षा', (1, 0, 2, 10), True)]
    pieces, _, changes, _, _, _ = engine._rewrite([word], [[(b, b) for b in boxes]],
                                                 [centers], readings)
    assert [(piece.text, repaired) for piece, repaired in pieces] == [('शिक्षा', True)]
    assert len(changes) == 1


def test_hindi_reading_keeps_date_on_another_line():
    words = [pdf.Word(text, 'Font', False, box, line, 0, box)
             for line, (text, box) in enumerate([('04.12.2027', (0, 0, 10, 5)),
                                                ('शदनवर', (0, 5, 6, 10))])]
    boxes = [[(word.box, word.box)] * len(word.text) for word in words]
    centers = [[(2, y)] * len(word.text) for word, y in zip(words, (2, 8))]
    readings = [('शनिवार', (0, 0, 10, 10), True)]
    pieces, _, changes, _, _, _ = engine._rewrite(words, boxes, centers, readings)
    assert [(piece.text, repaired) for piece, repaired in pieces] == [
        ('04.12.2027', False), ('शनिवार', True)]
    assert changes[0][1] == 'शदनवर'
