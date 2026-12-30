import argparse
from collections import Counter
import json
from pathlib import Path

import pikepdf
import pypdfium2

from .legacy import to_unicode
from .pdf import find, read_words, repair


def main():
    parser = argparse.ArgumentParser(prog='zero_results')
    commands = parser.add_subparsers(dest='command', required=True)
    fix = commands.add_parser('fix')
    fix.add_argument('file', type=Path)
    fix.add_argument('-o', type=Path)
    fix.add_argument('--force', action='store_true')
    commands.add_parser('look').add_argument('file', type=Path)
    search = commands.add_parser('find')
    search.add_argument('file', type=Path)
    search.add_argument('word')
    server = commands.add_parser('serve')
    server.add_argument('--port', type=int, default=8000)
    watcher = commands.add_parser('watch')
    watcher.add_argument('folder', type=Path)
    watcher.add_argument('--out', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'serve':
            from .web import serve
            serve(args.port)
            return 0
        if args.command == 'watch':
            from .watch import watch
            watch(args.folder, args.out)
            return 0
        if args.command == 'fix':
            output = args.o or args.file.with_suffix('.searchable.pdf')
            report = repair(args.file, output, force=args.force)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return int(any(report['pixels_differing']))
        if args.command == 'find':
            print(find(args.file, args.word))
        else:
            words = [word for page in read_words(args.file) for word in page]
            for (name, legacy), count in Counter((w.font, w.legacy) for w in words).items():
                print(f'{name}\t{count} words' + ('\tlegacy' if legacy else ''))
            for word in [w for w in words if w.legacy][:10]:
                result, doubtful = to_unicode(word.text)
                print(f'{word.text} → {result}' + (' (doubtful)' if doubtful else ''))
    except (ValueError, OSError, pikepdf.PdfError, pypdfium2.PdfiumError) as exc:
        parser.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
