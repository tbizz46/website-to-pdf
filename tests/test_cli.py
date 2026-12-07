import subprocess
import sys

import pytest

from website_to_pdf import cli, worker


def test_cli_bounds_worker_lifetime_and_explains_timeout(monkeypatch, capsys, tmp_path):
    stopped = []

    class Process:
        def __init__(self, command, **kwargs):
            assert command[1:3] == ['-m', 'website_to_pdf.worker']
            assert command[-1] == 'maxroll'

        def communicate(self, timeout):
            raise subprocess.TimeoutExpired('conversion', timeout)

    monkeypatch.setattr(sys, 'argv', ['website-to-pdf',
        'https://maxroll.gg/d4/planner/7vu83u0t#3', '--timeout', '2',
        '-o', str(tmp_path / 'output.pdf')])
    monkeypatch.setattr(cli.subprocess, 'Popen', Process)
    monkeypatch.setattr(cli, 'stop_conversion', lambda process: stopped.append(process))
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1
    assert len(stopped) == 1
    assert 'stopped after 2 seconds' in capsys.readouterr().err
    assert not (tmp_path / 'output.pdf').exists()


def test_worker_publishes_only_finished_exports_and_protects_existing_files(monkeypatch, tmp_path):
    output = tmp_path / 'existing.pdf'
    output.write_bytes(b'original document')
    monkeypatch.setattr(sys, 'argv', ['worker', 'https://example.com', str(output), 'A4', 'article'])
    monkeypatch.setattr(worker, 'fetch_html', lambda url: ('<p>Source</p>', url))
    monkeypatch.setattr(worker, 'build_document', lambda *args: ('Title', 'safe html'))
    monkeypatch.setattr(worker, 'render_pdf', lambda document, destination, paper:
                        destination.write_bytes(b'new document'))
    assert worker.main() == 1
    assert output.read_bytes() == b'original document'
    assert not list(tmp_path.glob('.website-to-pdf-*'))
