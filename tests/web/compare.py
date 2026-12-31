"""Run with TESSDATA=/path/to/tessdata python3 tests/web/compare.py FOLDER."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
from time import perf_counter
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ('found', 'words', 'verdict', 'kind')
PREFIX = '/pdf-checker'


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        # Exercise the relative URLs used on a GitHub Pages project site.
        if path.startswith(PREFIX + '/'):
            return super().translate_path(path[len(PREFIX):])
        return str(ROOT / 'docs' / '.missing')

    def log_message(self, *args):
        pass


def timed(check):
    start = perf_counter()
    try:
        row = check()
        result = {field: row[field] for field in FIELDS}
    except Exception as exc:
        result = dict.fromkeys(FIELDS)
        result['error'] = str(exc)
    result['seconds'] = round(perf_counter() - start, 3)
    return result


def compare(paths, folder, python_check):
    report = {'files': [], 'external_requests': []}
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=ROOT / 'docs')) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                context = browser.new_context(service_workers='block')
                port = server.server_port

                def external(url):
                    parsed = urlsplit(url)
                    return parsed.scheme not in ('blob', 'data', 'about') and (
                        parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or parsed.port != port
                    )

                def observe(request):
                    if external(request.url):
                        report['external_requests'].append({'method': request.method, 'url': request.url})

                context.on('request', observe)
                context.route('**/*', lambda route: route.abort() if external(route.request.url) else route.continue_())
                page = context.new_page()
                page.goto(f'http://127.0.0.1:{port}{PREFIX}/')
                page.wait_for_function('!!window.checkerApi?.checkFile')
                page.evaluate("""() => {
                    const input = document.createElement('input');
                    input.type = 'file';
                    input.id = 'compare-input';
                    input.hidden = true;
                    document.body.append(input);
                }""")

                def browser_check(path):
                    field = page.locator('#compare-input')
                    field.set_input_files(path)
                    return field.evaluate('input => window.checkerApi.checkFile(input.files[0])')

                for path in paths:
                    web = timed(lambda: browser_check(path))
                    native = timed(lambda: python_check(path))
                    differences = {field: {'browser': web[field], 'python': native[field]}
                                   for field in FIELDS if web[field] != native[field]}
                    report['files'].append({'file': str(path.relative_to(folder)), 'browser': web,
                                            'python': native, 'differences': differences})
                browser.close()
        finally:
            server.shutdown()
            thread.join()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('-o', '--output', type=Path, default=Path('web-compare.json'))
    args = parser.parse_args()
    folder = args.folder.resolve()
    paths = sorted(path for path in folder.rglob('*') if path.is_file() and path.suffix.lower() == '.pdf')
    if not paths:
        parser.error('No PDFs found in the folder.')
    sys.path.insert(0, str(ROOT))
    from zero_results.check import check

    report = compare(paths, folder, check)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
