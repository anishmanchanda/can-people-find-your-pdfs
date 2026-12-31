import asyncio
from io import BytesIO
import json
from math import ceil
from pathlib import Path
import shutil
import subprocess
from urllib.error import HTTPError
from urllib.parse import quote

from PIL import Image
import pikepdf
import pytest

from test_pdf import make_pdf
from test_web import Client
from zero_results import check as engine, respell, web
from zero_results.pdf import render_scale


WORDS = 'भारत सरकार कार्यालय सूचना विकास विभाग योजना सेवा'.split()


@pytest.fixture
def ocr(monkeypatch):
    def read(image, folder):
        return [(word, 98, (100, 100, 100, 30)) for word in WORDS]

    monkeypatch.setattr(engine, 'ocr', read)


@pytest.mark.parametrize(('stored', 'verdict', 'found', 'kind'), [
    (' '.join(WORDS), 'fine', len(WORDS), None),
    ('abcdefghijklm nopqrstuvwxyz', 'broken', 0, None),
    ('नेपाल विद्यालय कक्षाका विद्यार्थी', 'broken', 0, 'wrong letters'),
    ('', 'no text at all', 0, None),
])
def test_check_text(tmp_path, ocr, stored, verdict, found, kind):
    path = tmp_path / 'source.pdf'
    if stored:
        make_pdf(path, composite=True, custom_word=stored, font_name='ModernHindi')
        with pikepdf.open(path, allow_overwriting_input=True) as document:
            page = document.pages[0]
            line = page.Contents.read_bytes().splitlines()[0]
            page.Contents = document.make_stream(line.replace(b'/Hin 20 Tf', b'/Hin 8 Tf'))
            document.save(path)
    else:
        with pikepdf.new() as document:
            document.add_blank_page()
            document.save(path)
    result = engine.check(path)
    assert (result['verdict'], result['words'], result['found']) == (verdict, len(WORDS), found)
    assert result['kind'] == kind
    if found:
        assert result['proof'] is None
    else:
        assert result['proof']['word'] in WORDS
        assert result['proof']['page'] == 1
        with Image.open(BytesIO(engine.crop(path, result['proof']))) as image:
            assert image.format == 'PNG'
            assert image.width > 100


@pytest.fixture
def client():
    with asyncio.Runner() as runner:
        lifespan = web.app.router.lifespan_context(web.app)
        runner.run(lifespan.__aenter__())
        try:
            yield Client(runner)
        finally:
            runner.run(lifespan.__aexit__(None, None, None))


def settled(client, url):
    async def wait():
        for _ in range(200):
            result = json.loads(await client._request(url, None, 'application/pdf', {}))
            if result['state'] in ('ready', 'error'):
                return result
            await asyncio.sleep(.02)
        pytest.fail('Check did not finish')

    return client.runner.run(wait())


def test_filename_is_display_only(client, tmp_path, ocr):
    path = tmp_path / 'source.pdf'
    make_pdf(path)
    name = '../../../outside.pdf' + 'अ' * 150
    key = json.loads(client.request('/api/check', path.read_bytes(), **{'X-Filename': quote(name)}))['id']
    url = '/api/check/' + key
    result = settled(client, url)
    assert result['state'] == 'ready'
    assert result['name'] == name[:120]
    assert sorted(item.name for item in (web.app.state.folder / key).iterdir()) == ['original.pdf']
    with Image.open(BytesIO(client.request(url + '/proof'))) as image:
        assert image.format == 'PNG'
    assert not (web.app.state.folder.parent / 'outside.pdf').exists()


def test_queue_limit(client):
    async def fill():
        async with web.app.state.pdf_lock:
            for _ in range(20):
                await client._request('/api/check', b'%PDF-1.7', 'application/pdf', {})
            with pytest.raises(HTTPError) as error:
                await client._request('/api/check', b'%PDF-1.7', 'application/pdf', {})
            assert error.value.code == 503
            assert error.value.read() == b'Too many checks are waiting. Try again shortly.'

    client.runner.run(fill())


def test_repair_still_missing(client, tmp_path, ocr, monkeypatch):
    path = tmp_path / 'source.pdf'
    make_pdf(path, custom_word='Hkkjr Hkkjr Hkkjr Hkkjr')

    def ineffective_repair(source, target, *, force):
        assert force
        shutil.copyfile(source, target)
        return {'fonts_repaired': 1}

    monkeypatch.setattr(respell, 'pdf_repair', ineffective_repair)
    key = json.loads(client.request('/api/check', path.read_bytes()))['id']
    url = '/api/check/' + key
    original = settled(client, url)
    assert original['verdict'] == 'broken'
    assert original['kind'] == 'old font'
    client.request(url + '/repair', b'')
    result = settled(client, url)
    assert result['after'] == {'found': 0, 'words': len(WORDS), 'share': 0,
                               'verdict': 'broken', 'same_proof_found': False}
    assert result['message'] == 'The example word is still missing.'
    assert client.request(url + '/download') == path.read_bytes()


@pytest.mark.skipif(shutil.which('node') is None, reason='Node is needed to test browser CSV generation')
def test_csv_formula_guard():
    script = Path(web.STATIC / 'check.js').read_text(encoding='utf-8')
    subprocess.run(['node', '-'], input=script + r'''
const assert = require('node:assert/strict');
for (const prefix of ['=', '+', '-', '@']) {
  assert.equal(csvCell(prefix + '1'), '"\'' + prefix + '1"');
}
assert.equal(csvCell('a,"b"'), '"a,""b"""');
assert.ok(csvReport([{kind: 'scan'}]).includes(',"kind"\r\n'));
assert.ok(csvReport([{kind: 'scan'}]).endsWith(',"scan"\r\n'));
assert.equal(kindSummary([{kind: 'scan'}, {kind: 'scan'}]), '');
assert.equal(kindSummary(['scan', 'old font', 'wrong letters', 'wrong letters'].map(kind => ({kind}))),
             '2 store the wrong letters, 1 uses an old font, 1 is a scan.');
assert.ok(csvReport([{name: '=1'}]).startsWith('\uFEFF"name",'));
assert.ok(csvReport([{name: '=1'}]).includes("\r\n\"'=1\","));
''', text=True, check=True)

def make_picture(path, kind, *, signed=False):
    with pikepdf.new() as doc:
        page = doc.add_blank_page(page_size=(240, 200))
        image = doc.make_stream(bytes([190]) * 100)
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = image.Height = 10
        image.ColorSpace = pikepdf.Name.DeviceGray
        image.BitsPerComponent = 8
        page.Resources.XObject = pikepdf.Dictionary(Picture=image)
        page.Resources.Font = pikepdf.Dictionary(Helv=pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
        width, height = (100, 60) if kind == 'picture of Hindi' else (240, 140)
        content = f'q {width} 0 0 {height} 0 {200 - height} cm /Picture Do Q'
        if kind == 'scan read as English':
            content += ' BT /Helv 12 Tf 3 Tr 10 165 Td (dqr-so) Tj 0 -80 Td (ftarthree qrantwo ftarq qron) Tj ET'
        if kind != 'scan':
            content += ' BT /Helv 12 Tf 10 20 Td (This English text is outside the picture.) Tj ET'
        page.Contents = doc.make_stream(content.encode())
        if signed:
            doc.Root.TestSignature = doc.make_indirect(pikepdf.Dictionary(
                Type=pikepdf.Name.Sig, ByteRange=[0, 20, 30, 10], Contents=b'test'))
        doc.save(path)


@pytest.fixture
def picture_ocr(monkeypatch):
    def read(image, folder):
        scale = image.width / 240
        for word, x, y, width, conf in [('भारत', 10, 24, 32, 98), ('सरकार', 46, 24, 33, 98),
                                        ('1234', 10, 41, 30, 98), ('सूचना', 55, 41, 29, 84),
                                        ('outside', 10, 173, 42, 98)]:
            yield word, conf, tuple(round(v * scale) for v in (x, y, width, 12))
    monkeypatch.setattr(engine, 'ocr', read)


@pytest.mark.parametrize('kind', engine.SCAN_KINDS)
def test_picture_kinds_and_repair(tmp_path, picture_ocr, kind):
    source, target = tmp_path / 'source.pdf', tmp_path / 'repaired.pdf'
    make_picture(source, kind)
    before = engine.check(source)
    assert before['kind'] == kind
    assert before['verdict'] == 'too little Hindi read'
    report = respell.respell(source, target)
    assert report['mode'] == 'scan'
    assert report['words_replaced'] == 3
    assert report['words_kept_unsure'] == 1
    assert report['pixels_differing'] == [0]
    assert [change['after'] for change in report['changes']] == ['भारत', 'सरकार', '1234']
    after = engine.check(target)
    assert (before['found'], after['found']) == (0, 2)
    stored = engine.poppler(target, 0)
    assert 'भारत सरकार' in stored and '1234' in stored
    assert 'dqr-so' not in stored
    if kind != 'scan':
        assert 'This English text is outside the picture.' in stored
    if kind == 'scan read as English':
        assert 'ftarthree qrantwo ftarq qron' in stored


def test_signed_scan_can_be_repaired_and_downloaded(client, tmp_path, picture_ocr):
    source = tmp_path / 'signed.pdf'
    make_picture(source, 'scan', signed=True)
    key = json.loads(client.request('/api/check', source.read_bytes()))['id']
    url = '/api/check/' + key
    assert settled(client, url)['can_repair']
    client.request(url + '/repair', b'')
    result = settled(client, url)
    assert result['downloadable']
    assert result['after']['signed']
    assert result['after']['picture_words'] == 3
    assert result['after']['mode'] == 'scan'
    assert client.request(url + '/download').startswith(b'%PDF-')


def test_scan_render_bounds():
    class Page:
        def get_size(self):
            return (7000, 5800)

    page = Page()
    scale = render_scale(page, 250)
    assert scale <= 250 / 72
    assert 11_990_000 <= ceil(7000 * scale) * ceil(5800 * scale) <= 12_000_000


def test_repair_command_leaves_a_fine_file_alone(tmp_path, monkeypatch, capsys):
    from zero_results import __main__ as cli
    monkeypatch.setattr(engine, 'check', lambda path: {'verdict': 'fine'})
    output = tmp_path / 'out.pdf'
    assert cli.repair_file(tmp_path / 'in.pdf', output) == 0
    assert not output.exists()
    assert 'Nothing to repair' in capsys.readouterr().out
