import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess

import pikepdf
import pypdfium2

from .legacy import to_unicode
from .pdf import find, read_words, repair


def check_files(inputs, csv_path):
    from .check import check

    paths = dict.fromkeys(path for source in inputs for path in (
        sorted(p for p in source.rglob('*') if p.is_file() and p.suffix.lower() == '.pdf')
        if source.is_dir() else [source]
    ))
    if not paths:
        raise ValueError('No PDFs found.')
    rows = []
    for path in paths:
        try:
            result = check(path)
            rows.append(dict(file=str(path), **{k: result[k] for k in
                             ('verdict', 'kind', 'pages', 'found', 'words', 'share')}, error=''))
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError,
                pikepdf.PdfError, pypdfium2.PdfiumError) as exc:
            rows.append(dict(file=str(path), verdict='error', error=str(exc)))
    severity = {'error': 0, 'no text at all': 1, 'broken': 2, 'partly broken': 3,
                'too little Hindi read': 4, 'fine': 5}
    rows.sort(key=lambda row: (severity[row['verdict']], row.get('share') or 0, row['file']))
    for row in rows:
        detail = row['error'] or f"{row['found']}/{row['words']} words"
        print(f"{row['file']}\t{row['verdict']}\t{' '.join(detail.splitlines())}")
    if csv_path:
        with csv_path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, ('file', 'verdict', 'kind', 'pages', 'found',
                                             'words', 'share', 'error'))
            writer.writeheader()
            writer.writerows(rows)
    return int(any(row['error'] for row in rows))


def repair_file(path, output):
    from .check import check
    from .respell import repair_kind

    before = check(path)
    if before['verdict'] in ('fine', 'too little Hindi read'):
        print(f"Nothing to repair: {before['verdict']}.")
        return 0
    report = repair_kind(path, output, before['kind'])
    if not report or not output.is_file() or any(report.get('pixels_differing', ())):
        print('This file could not be repaired. Export the original document again.')
        return 1
    after = check(output)
    print(f"Fault: {before['kind']}")
    print(f"Search found {before['found']} of {before['words']} words before, "
          f"{after['found']} of {after['words']} after.")
    print(f'Saved {output}. The pages look the same. Check names and numbers before you rely on them.')
    if report.get('signature'):
        print('The copy has lost its digital signature. Keep the original.')
    return 0


def main():
    parser = argparse.ArgumentParser(prog='zero_results')
    commands = parser.add_subparsers(dest='command', required=True)
    fix = commands.add_parser('fix')
    fix.add_argument('file', type=Path)
    fix.add_argument('-o', type=Path)
    fix.add_argument('--force', action='store_true')
    checker = commands.add_parser('check')
    checker.add_argument('inputs', nargs='+', type=Path)
    checker.add_argument('--csv', type=Path)
    spelling = commands.add_parser('respell')
    spelling.add_argument('file', type=Path)
    spelling.add_argument('--force', action='store_true')
    mender = commands.add_parser('repair', help='check a PDF, repair it, and check the copy')
    mender.add_argument('file', type=Path)
    mender.add_argument('-o', type=Path)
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
        if args.command == 'check':
            return check_files(args.inputs, args.csv)
        if args.command == 'repair':
            return repair_file(args.file, args.o or args.file.with_suffix('.searchable.pdf'))
        if args.command == 'respell':
            from .respell import respell
            report = respell(args.file, args.file.with_suffix('.searchable.pdf'), force=args.force)
            print(json.dumps(report, ensure_ascii=False, indent=2))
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
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError,
            pikepdf.PdfError, pypdfium2.PdfiumError) as exc:
        parser.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
