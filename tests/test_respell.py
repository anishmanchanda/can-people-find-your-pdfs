from contextlib import closing
import re

import pikepdf
import pypdfium2
import pytest

from test_pdf import make_pdf
from zero_results import check, pdf, respell as engine


@pytest.fixture
def wrong_map(tmp_path, monkeypatch):
    def make(*, composite=True, **options):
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
            if composite:
                mapping = re.sub(rb'(?m)^(<[0-9A-F]+>) <093F>$', rb'\1 <0936>', mapping)
            else:
                for glyph, char in zip('ABCDEFJKLMN', 'शशक्षासूचना', strict=True):
                    mapping = mapping.replace(f'<{ord(glyph):02X}> <{ord(glyph):04X}>'.encode(),
                                              f'<{ord(glyph):02X}> <{ord(char):04X}>'.encode())
            font.ToUnicode = doc.make_stream(mapping)
            doc.save(source)
        words = pdf.read_words(source)[0]
        assert any(word.text == 'शशक्षा' for word in words)
        with closing(pypdfium2.PdfDocument(source)) as doc, closing(doc[0]) as page:
            boxes = {}
            for dpi in (150, 250):
                size = engine._render(page, dpi).size
                boxes[size] = [(word.text, engine._device_box(page, size, word.box)) for word in words]

        def ocr(image, folder):
            for text, (left, top, right, bottom) in boxes[image.size]:
                if text == 'शशक्षा':
                    yield 'शिक्षा', 98, (left, top, right - left, bottom - top)
                elif text == 'सूचना':
                    yield 'सूचि', 84, (left, top, right - left, bottom - top)

        monkeypatch.setattr(check, 'ocr', ocr)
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
    for path, expected in ((source, 'शशक्षा'), (target, 'शिक्षा')):
        with closing(pypdfium2.PdfDocument(path)) as doc, closing(doc[0]) as page:
            with closing(page.get_textpage()) as text:
                stored = text.get_text_bounded()
        assert all(word in stored for word in (expected, 'सूचना', 'Hindi', 'English', '123!'))


def test_respell_refuses_scan(tmp_path):
    source, target = tmp_path / 'scan.pdf', tmp_path / 'repaired.pdf'
    with pikepdf.new() as doc:
        doc.add_blank_page()
        doc.save(source)
    with pytest.raises(ValueError, match='^This file is a picture of text. It needs OCR, not a repair.$'):
        engine.respell(source, target)
    assert not target.exists()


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
    ([('शश', 0, 15), ('क्षा', 15, 30)], [('शिक्षा', 0, 30, True)], 'शिक्षा'),
    ([('शशक्षासूचना', 0, 60)], [('शिक्षा', 0, 27, True), ('सूचना', 30, 60, True)],
     'शिक्षा सूचना'),
    ([('शशक्षासूचना', 0, 60)], [('शिक्षा', 0, 27, True), ('सूचना', 30, 60, False)],
     None),
    ([('(शशक्षा),', 0, 35)], [('शिक्षा', 3, 33, True)], '(शिक्षा),'),
])
def test_match_groups(stored, picture, expected):
    boxes = [(left, 0, right, 10) for _, left, right in stored]
    words = [pdf.Word(text, 'Hindi', False, box, 0, 0, box)
             for (text, *_), box in zip(stored, boxes)]
    recognized = [(text, (left, 0, right, 10), trusted)
                  for text, left, right, trusted in picture]
    groups, unsure = engine._rewrite(words, boxes, set(range(len(words))), recognized)
    if expected:
        indices, _, _, result, _ = groups[0]
        assert indices == list(range(len(words)))
        assert result == expected
        assert unsure == 0
    else:
        assert not groups
        assert unsure == len(words)
