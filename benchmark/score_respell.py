"""Score repaired page-one text using the supplied independent word lists."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
from time import perf_counter

import pypdfium2

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from zero_results.check import norm, poppler
from zero_results.respell import respell

OFFICES = ('mp', 'rajasthan', 'rbi', 'rajbhasha', 'upsc', 'cbse')


def texts(path):
    with (closing(pypdfium2.PdfDocument(path)) as document, closing(document[0]) as page,
          closing(page.get_textpage()) as text):
        return norm(text.get_text_bounded()), norm(poppler(path, 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('offices', nargs='*', metavar='OFFICE')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    offices = args.offices or OFFICES
    if any(office not in OFFICES for office in offices):
        parser.error(f'Choose from {", ".join(OFFICES)}.')
    base = REPO.parent
    files = json.loads((base / 'repair-test-files.json').read_text())
    words = json.loads((base / 'repair-test-words.json').read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    for office in offices:
        src = base / 'sample' / 'pdf' / files[office]
        dst = args.output / f'{office}.pdf'
        start = perf_counter()
        report = respell(src, dst, force=True)
        report['seconds'] = round(perf_counter() - start, 2)
        before, after = texts(src), texts(dst)
        report['before'] = [word for word in words[office] if any(norm(word) in t for t in before)]
        report['after'] = [word for word in words[office] if any(norm(word) in t for t in after)]
        report['after_both_readers'] = [word for word in words[office] if all(norm(word) in t for t in after)]
        (args.output / f'{office}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(office, len(report['before']), '→', len(report['after']), '/', len(words[office]),
              f'{report["seconds"] / report["pages"]:.2f} s/page',
              f'{sum(report["pixels_differing"])} changed pixels',
              f'{len(report["lost"])} lost', flush=True)


if __name__ == '__main__':
    main()
