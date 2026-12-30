import asyncio
from io import BytesIO
import json
import pikepdf
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit

from PIL import Image
import pytest

from test_pdf import make_pdf
from zero_results.web import app


class Client:
    def __init__(self, runner):
        self.runner = runner

    def request(self, url, data=None, content_type='application/pdf', **headers):
        return self.runner.run(self._request(url, data, content_type, headers))

    async def _request(self, url, data, content_type, headers):
        parsed = urlsplit(url)
        headers = [(key.lower().encode(), value.encode())
                   for key, value in {'Host': 'localhost', 'Content-Type': content_type, **headers}.items()]
        scope = dict(type='http', asgi={'version': '3.0', 'spec_version': '2.4'},
                     method='GET' if data is None else 'POST', scheme='http',
                     http_version='1.1', path=parsed.path, query_string=parsed.query.encode(),
                     headers=headers, client=('test', 0), server=('test', 80))
        incoming = iter([dict(type='http.request', body=data or b'')])
        messages = []

        async def receive():
            message = next(incoming, None)
            return message if message is not None else await asyncio.Future()

        async def send(message):
            messages.append(message)

        await app(scope, receive, send)
        code = messages[0]['status']
        body = b''.join(message.get('body', b'') for message in messages)
        if code >= 400:
            raise HTTPError(url, code, '', {}, BytesIO(body))
        return body

    def settled(self, url):
        deadline = monotonic() + 10
        while monotonic() < deadline:
            status = json.loads(self.request(url))
            if status['state'] != 'working':
                return status
            self.runner.run(asyncio.sleep(.02))
        pytest.fail('Repair did not finish')


@pytest.fixture(scope='module')
def server():
    with asyncio.Runner() as runner:
        lifespan = app.router.lifespan_context(app)
        runner.run(lifespan.__aenter__())
        try:
            yield Client(runner)
        finally:
            runner.run(lifespan.__aexit__(None, None, None))


def test_upload_repair_search_and_path_tricks(server, tmp_path):
    path = tmp_path / 'source.pdf'
    make_pdf(path)
    upload = json.loads(server.request('/api/upload', path.read_bytes(),
                                **{'X-Filename': '../<script>../../outside.pdf',
                                   'Content-Disposition': 'attachment; filename="../../outside.pdf"'}))
    key = upload['id']
    assert len(key) == 32 and key.isalnum()
    folder = app.state.folder / key
    url = '/api/jobs/' + key
    status = server.settled(url)
    assert (status['state'], status['pages'], status['pixels']) == ('ready', 1, 0)
    assert sorted(p.name for p in folder.iterdir()) == ['original.pdf', 'repaired.pdf']
    assert not (app.state.folder.parent / 'outside.pdf').exists()

    query = urlencode({'q': 'भारत'})
    page = url + '/pages/1'
    results = json.loads(server.request(page + '/search?' + query))
    assert results['original'] == {'count': 0, 'boxes': []}
    assert results['repaired']['count'] == 1
    assert len(results['repaired']['boxes']) == 1
    x1, y1, x2, y2 = results['repaired']['boxes'][0]
    assert 0 < x1 < x2 < 1 and 0 < y1 < y2 < 1

    lines = json.loads(server.request(page))
    assert 'भारत' in lines['suggestions']
    assert 'Hkkjr' in lines['lines'][0]['original']
    assert 'भारत' in lines['lines'][0]['repaired']
    assert lines['review'] == []
    with Image.open(BytesIO(server.request(page + '/image/difference'))) as diff:
        assert diff.getbbox() is None
    assert server.request(url + '/download/pdf').startswith(b'%PDF-')
    assert json.loads(server.request(url + '/download/report'))['words_repaired'] == 2


def test_bad_file(server):
    with pytest.raises(HTTPError) as error:
        server.request('/api/upload', b'hello')
    assert error.value.code == 415
    with pytest.raises(HTTPError) as error:
        server.request('/api/upload', b'%PDF-1.7', content_type='text/plain')
    assert error.value.code == 415


def test_no_legacy(server, tmp_path):
    path = tmp_path / 'clean.pdf'
    make_pdf(path, legacy=False)
    upload = json.loads(server.request('/api/upload', path.read_bytes()))
    status = server.settled('/api/jobs/' + upload['id'])
    assert status['state'] == 'clean'
    assert status['message'] == ('No old Hindi font that this tool knows was found. Nothing was changed. '
                                 "If the page shows Hindi, its font isn't supported yet.")


def test_signed_requires_confirmation(server, tmp_path):
    path = tmp_path / 'signed.pdf'
    make_pdf(path, signed=True)
    upload = json.loads(server.request('/api/upload', path.read_bytes()))
    url = '/api/jobs/' + upload['id']
    assert server.settled(url)['state'] == 'signed'
    server.request(url + '/force', b'')
    assert server.settled(url)['state'] == 'ready'


def test_review_includes_doubtful_word_and_crop_coordinates(server, tmp_path):
    path = tmp_path / 'review.pdf'
    make_pdf(path, custom_word='vksk', rotation=90)
    upload = json.loads(server.request('/api/upload', path.read_bytes()))
    url = '/api/jobs/' + upload['id']
    assert server.settled(url)['review_pages'] == {'1': 1}
    page = json.loads(server.request(url + '/pages/1'))
    entry, = page['review']
    assert entry['stored'] == 'vksk'
    assert entry['reading'] == 'ओा'
    assert entry['doubtful']
    x1, y1, x2, y2 = entry['box']
    assert 0 < x1 < x2 < 1 and 0 < y1 < y2 < 1


def test_review_keeps_hundreds_of_words_and_both_outcomes(server, tmp_path):
    path = tmp_path / 'review.pdf'
    make_pdf(path, custom_word='a☃', composite=True)
    with pikepdf.open(path, allow_overwriting_input=True) as doc:
        page = doc.pages[0]
        # The composite fixture assigns CID 3 to 'a' and CID 6 to the snowman.
        row = '[' + '<0003> -1000 ' * 15 + '<0006>] TJ T*\n'
        page.Contents = doc.make_stream(('BT /Hin 4 Tf 20 130 Td 5 TL\n' + row * 20 + 'ET').encode())
        doc.save(path)
    upload = json.loads(server.request('/api/upload', path.read_bytes()))
    url = '/api/jobs/' + upload['id']
    assert server.settled(url)['review_pages'] == {'1': 320}
    entries = json.loads(server.request(url + '/pages/1'))['review']
    assert sum(entry['doubtful'] and entry['reading'] == 'ं'
               and entry['reason'] == 'Invalid Hindi mark order' for entry in entries) == 300
    assert sum(not entry['doubtful'] and entry['stored'] == '☃' for entry in entries) == 20


@pytest.mark.parametrize(('stored', 'message'), [
    ('', 'This looks like a scan. There is no stored text to repair.'),
    ('भारत', 'The Hindi in this file is already stored correctly. Nothing was changed.'),
])
def test_clean_findings(server, tmp_path, stored, message):
    import pikepdf as pdf
    from zero_results.pdf import repair

    source = tmp_path / 'source.pdf'
    if stored:
        make_pdf(source, composite=True, custom_word=stored, font_name='ModernHindi')
    else:
        with pdf.new() as doc:
            doc.add_blank_page()
            doc.save(source)
    output = tmp_path / 'repaired.pdf'
    assert repair(source, output)['finding'] == message
    assert not output.exists()
    upload = json.loads(server.request('/api/upload', source.read_bytes()))
    status = server.settled('/api/jobs/' + upload['id'])
    assert (status['state'], status['message']) == ('clean', message)
