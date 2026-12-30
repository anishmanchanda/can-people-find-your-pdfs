from test_pdf import make_pdf
from zero_results.pdf import find
from zero_results.watch import FolderWatcher


def test_watcher_waits_for_stable_pdf_and_skips_done(tmp_path, capsys):
    fixture = tmp_path / 'fixture'
    make_pdf(fixture)
    original = fixture.read_bytes()
    source = tmp_path / 'notice.PDF'
    source.write_bytes(original[:100])
    watcher = FolderWatcher(tmp_path)
    target = tmp_path / 'searchable' / source.name

    watcher.poll()
    assert not target.exists()
    source.write_bytes(original)
    watcher.poll()
    assert not target.exists()
    watcher.poll()
    assert find(target, 'भारत') == 1
    assert source.read_bytes() == original
    watcher.poll()
    assert len(capsys.readouterr().out.splitlines()) == 1

    saved = target.stat().st_mtime_ns
    restarted = FolderWatcher(tmp_path)
    restarted.poll()
    restarted.poll()
    assert target.stat().st_mtime_ns == saved
    assert 'Already done' in capsys.readouterr().out
