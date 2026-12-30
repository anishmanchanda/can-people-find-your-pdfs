"""Repair PDFs once they have settled in a drop folder."""
from pathlib import Path
from time import sleep

import pikepdf
import pypdfium2

from .pdf import repair


class FolderWatcher:
    def __init__(self, folder, output=None):
        self.folder = Path(folder).resolve()
        if not self.folder.is_dir():
            raise ValueError('Choose an existing folder to watch.')
        self.output = Path(output).resolve() if output else self.folder / 'searchable'
        if self.output.resolve() == self.folder:
            raise ValueError('Choose a separate output folder.')
        self.output.mkdir(parents=True, exist_ok=True)
        self.pending = {}
        self.done = set()

    def poll(self):
        current = {}
        for source in sorted(self.folder.iterdir()):
            if source.suffix.lower() != '.pdf' or source.is_symlink() or not source.is_file():
                continue
            if source in self.done:
                continue
            try:
                stat = source.stat()
            except FileNotFoundError:
                continue
            stamp = (stat.st_size, stat.st_mtime_ns)
            current[source] = stamp
            if self.pending.get(source) != stamp:
                continue
            target = self.output / source.name
            try:
                if target.exists() or target.is_symlink():
                    message = 'Already done'
                else:
                    report = repair(source, target)
                    message = report['status']
            except (ValueError, OSError, pikepdf.PdfError, pypdfium2.PdfiumError) as exc:
                message = str(exc)
            message = ' '.join(message.splitlines())
            print(f'{source.name!r} — {message}', flush=True)
            self.done.add(source)
        self.pending = current


def watch(folder, output=None):
    watcher = FolderWatcher(folder, output)
    try:
        while True:
            watcher.poll()
            sleep(2)
    except KeyboardInterrupt:
        pass
