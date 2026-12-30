from contextlib import closing
from io import BytesIO
import json
import socket
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from PIL import Image
import pytest
import uvicorn

from test_pdf import make_pdf
from zero_results.web import app


@pytest.fixture(scope='module')
def server():
    config = uvicorn.Config(app, log_level='error', loop='asyncio', http='h11', ws='none')
    server = uvicorn.Server(config)
    with closing(socket.socket()) as listener:
        listener.bind(('127.0.0.1', 0))
        thread = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started and monotonic() < deadline:
                sleep(.01)
            assert server.started
            yield f'http://127.0.0.1:{listener.getsockname()[1]}'
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def request(url, data=None, content_type='application/pdf', **headers):
    with urlopen(Request(url, data=data, headers={'Content-Type': content_type, **headers}),
                 timeout=10) as response:
        return response.read()


def settled(url):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        status = json.loads(request(url))
        if status['state'] != 'working':
            return status
        sleep(.02)
    pytest.fail('Repair did not finish')


def test_upload_repair_search_and_path_tricks(server, tmp_path):
    path = tmp_path / 'source.pdf'
    make_pdf(path)
    upload = json.loads(request(server + '/api/upload', path.read_bytes(),
                                **{'X-Filename': '../<script>../../outside.pdf',
                                   'Content-Disposition': 'attachment; filename="../../outside.pdf"'}))
    key = upload['id']
    assert len(key) == 32 and key.isalnum()
    folder = app.state.folder / key
    url = server + '/api/jobs/' + key
    status = settled(url)
    assert (status['state'], status['pages'], status['pixels']) == ('ready', 1, 0)
    assert sorted(p.name for p in folder.iterdir()) == ['original.pdf', 'repaired.pdf']
    assert not (app.state.folder.parent / 'outside.pdf').exists()

    query = urlencode({'q': 'भारत'})
    page = url + '/pages/1'
    results = json.loads(request(page + '/search?' + query))
    assert results['original'] == {'count': 0, 'boxes': []}
    assert results['repaired']['count'] == 1
    assert len(results['repaired']['boxes']) == 1
    x1, y1, x2, y2 = results['repaired']['boxes'][0]
    assert 0 < x1 < x2 < 1 and 0 < y1 < y2 < 1

    lines = json.loads(request(page))
    assert 'भारत' in lines['suggestions']
    assert 'Hkkjr' in lines['lines'][0]['original']
    assert 'भारत' in lines['lines'][0]['repaired']
    assert lines['review'] == []
    with Image.open(BytesIO(request(page + '/image/difference'))) as diff:
        assert diff.getbbox() is None
    assert request(url + '/download/pdf').startswith(b'%PDF-')
    assert json.loads(request(url + '/download/report'))['words_repaired'] == 2


def test_bad_file(server):
    with pytest.raises(HTTPError) as error:
        request(server + '/api/upload', b'hello')
    assert error.value.code == 415
    with pytest.raises(HTTPError) as error:
        request(server + '/api/upload', b'%PDF-1.7', content_type='text/plain')
    assert error.value.code == 415


def test_no_legacy(server, tmp_path):
    path = tmp_path / 'clean.pdf'
    make_pdf(path, legacy=False)
    upload = json.loads(request(server + '/api/upload', path.read_bytes()))
    status = settled(server + '/api/jobs/' + upload['id'])
    assert status['state'] == 'clean'
    assert status['message'] == "This file's text is already fine, or it's a scan. Nothing was changed."


def test_signed_requires_confirmation(server, tmp_path):
    path = tmp_path / 'signed.pdf'
    make_pdf(path, signed=True)
    upload = json.loads(request(server + '/api/upload', path.read_bytes()))
    url = server + '/api/jobs/' + upload['id']
    assert settled(url)['state'] == 'signed'
    request(url + '/force', b'')
    assert settled(url)['state'] == 'ready'


def test_review_includes_doubtful_word_and_crop_coordinates(server, tmp_path):
    path = tmp_path / 'review.pdf'
    make_pdf(path, custom_word='vksk', rotation=90)
    upload = json.loads(request(server + '/api/upload', path.read_bytes()))
    url = server + '/api/jobs/' + upload['id']
    assert settled(url)['review_pages'] == {'1': 1}
    page = json.loads(request(url + '/pages/1'))
    entry, = page['review']
    assert entry['stored'] == 'vksk'
    assert entry['reading'] == 'ओा'
    x1, y1, x2, y2 = entry['box']
    assert 0 < x1 < x2 < 1 and 0 < y1 < y2 < 1
