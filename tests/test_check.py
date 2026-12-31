import asyncio
from io import BytesIO
import json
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
from zero_results import check as engine, web


WORDS = 'भारत सरकार कार्यालय सूचना विकास विभाग योजना सेवा'.split()


@pytest.fixture
def ocr(monkeypatch):
    def read(image, folder):
        return [(word, 98, (100, 100, 100, 30)) for word in WORDS]

    monkeypatch.setattr(engine, 'ocr', read)


@pytest.mark.parametrize(('stored', 'verdict', 'found'), [
    (' '.join(WORDS), 'fine', len(WORDS)),
    ('abcdefghijklm nopqrstuvwxyz', 'broken', 0),
    ('', 'no text at all', 0),
])
def test_check_text(tmp_path, ocr, stored, verdict, found):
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

    monkeypatch.setattr(web, 'repair', ineffective_repair)
    key = json.loads(client.request('/api/check', path.read_bytes()))['id']
    url = '/api/check/' + key
    original = settled(client, url)
    assert original['verdict'] == 'broken'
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
assert.ok(csvReport([{name: '=1'}]).startsWith('\uFEFF"name",'));
assert.ok(csvReport([{name: '=1'}]).includes("\r\n\"'=1\","));
''', text=True, check=True)
