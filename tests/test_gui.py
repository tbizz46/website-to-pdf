import os
import plistlib
import queue
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfReader

from website_to_pdf.gui import ConversionJob, PdfWindow, normalize_url, suggested_name


@pytest.mark.parametrize('value', [
    'https://maxroll.gg/d4/planner/7vu83u0t#3',
    '[My build](https://maxroll.gg/d4/planner/7vu83u0t#3)',
    "'https://maxroll.gg/d4/planner/7vu83u0t#3'",
    '  maxroll.gg/d4/planner/7vu83u0t#3  ',
])
def test_url_field_accepts_plain_and_formatted_links(value):
    assert normalize_url(value) == 'https://maxroll.gg/d4/planner/7vu83u0t#3'


@pytest.mark.parametrize('value', ['', 'not a website', 'javascript:alert(1)',
                                   'file:///etc/passwd', 'https://user:pass@example.com'])
def test_url_field_rejects_nonweb_inputs(value):
    with pytest.raises(ValueError, match='Paste a website URL'):
        normalize_url(value)


def test_suggested_filename_preserves_existing_exports(tmp_path):
    (tmp_path / 'auradin-guide.pdf').write_bytes(b'existing')
    assert suggested_name('https://maxroll.gg/d4/build-guides/auradin-guide', tmp_path) \
        == 'auradin-guide-2.pdf'


@pytest.fixture
def offline_backend(monkeypatch, tmp_path):
    # A test-only startup module is inherited by both real conversion subprocesses.
    # The GUI, CLI, worker, browser renderer and file publishing all run normally.
    startup = tmp_path / 'startup'
    startup.mkdir()
    (startup / 'sitecustomize.py').write_text('''
import sys
import time
from website_to_pdf import fetch
def fixture_fetch(url):
    if url.endswith('/slow'):
        print('Fixture worker started', file=sys.stderr, flush=True)
        time.sleep(30)
    return '<html><title>Desktop export</title><article><h1>Desktop export</h1><p>A real PDF created through the desktop conversion job.</p></article></html>', url
fetch.fetch_html = fixture_fetch
''')
    monkeypatch.setenv('PYTHONPATH', str(startup) + os.pathsep + os.environ.get('PYTHONPATH', ''))


def test_desktop_job_runs_real_converter_and_creates_pdf(offline_backend, tmp_path):
    events = queue.Queue()
    destination = tmp_path / 'desktop.pdf'
    job = ConversionJob('https://example.test', destination, 'Letter', events)
    job.run()
    received = list(events.queue)
    assert received[-1][0] == 'saved', received
    assert received[-1][1] == destination
    reader = PdfReader(destination)
    assert 'Desktop export' in reader.pages[0].extract_text()
    assert any(event[0] == 'progress' for event in received)


def test_cancel_before_start_does_not_launch_or_write(tmp_path):
    events = queue.Queue()
    destination = tmp_path / 'cancelled.pdf'
    job = ConversionJob('https://example.test', destination, 'A4', events)
    job.cancel()
    job.run()
    assert events.get_nowait() == ('cancelled',)
    assert not destination.exists()


def test_cancel_stops_running_conversion_without_publishing(offline_backend, tmp_path):
    events = queue.Queue()
    destination = tmp_path / 'cancelled-running.pdf'
    job = ConversionJob('https://example.test/slow', destination, 'A4', events)
    job.start()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        event = events.get(timeout=10)
        if event == ('progress', 'Fixture worker started'):
            break
        assert event[0] == 'progress', event
    else:
        pytest.fail('Conversion worker did not start')
    job.cancel()
    while time.monotonic() < deadline:
        event = events.get(timeout=10)
        if event[0] != 'progress':
            assert event == ('cancelled',)
            break
    else:
        pytest.fail('Conversion did not cancel')
    assert not destination.exists()


@pytest.fixture
def desktop():
    try:
        import tkinter as tk

        root = tk.Tk()
    except (ImportError, RuntimeError) as exc:
        if os.environ.get('REQUIRE_DESKTOP_TESTS'):
            pytest.fail(f'Desktop Tk runtime unavailable: {exc}')
        pytest.skip(f'Desktop Tk runtime unavailable: {exc}')
    except tk.TclError as exc:
        if os.environ.get('REQUIRE_DESKTOP_TESTS'):
            pytest.fail(f'Desktop display unavailable: {exc}')
        pytest.skip(f'No desktop display: {exc}')
    app = PdfWindow(root)
    root.update()
    yield root, app
    try:
        for token in root.tk.call('after', 'info'):
            root.after_cancel(token)
        root.destroy()
    except tk.TclError:
        pass


def test_window_save_dialog_progress_and_open_actions(desktop, offline_backend, monkeypatch, tmp_path):
    from tkinter import filedialog, messagebox

    root, app = desktop
    destination = tmp_path / 'my-guide.pdf'
    errors = []
    monkeypatch.setattr(filedialog, 'asksaveasfilename', lambda **kwargs: str(destination))
    monkeypatch.setattr(messagebox, 'showerror', lambda *args, **kwargs: errors.append(args))
    app.url.set('[Article](https://example.test)')
    app.save_button.invoke()
    assert app.url.get() == 'https://example.test'
    assert str(app.save_button['state']) == 'disabled'
    deadline = time.monotonic() + 30
    while app.job and time.monotonic() < deadline:
        root.update()
        time.sleep(0.02)
    assert not errors
    assert app.job is None
    assert destination.is_file()
    assert app.saved_path == destination
    assert str(app.open_button['state']) == 'normal'
    assert str(destination) in app.location.get()
    opened = []
    monkeypatch.setattr('website_to_pdf.gui.subprocess.Popen', lambda args, **kwargs: opened.append(args))
    app.open_button.invoke()
    app.reveal_button.invoke()
    assert len(opened) == 2
    assert str(destination) in opened[0]


def test_window_validates_before_opening_save_dialog(desktop, monkeypatch):
    from tkinter import filedialog

    _, app = desktop
    asked = []
    monkeypatch.setattr(filedialog, 'asksaveasfilename', lambda **kwargs: asked.append(kwargs))
    app.url.set('not a website')
    app.save()
    assert not asked
    assert app.job is None
    assert 'Paste a website URL' in app.status.get()


def test_desktop_preview(desktop):
    path = os.environ.get('GUI_SCREENSHOT')
    if not path or sys.platform != 'darwin':
        pytest.skip('Native Mac screenshot requested only by the macOS CI job.')
    root, app = desktop
    app.url.set('https://maxroll.gg/d4/build-guides/auradin-guide')
    root.geometry('720x520+100+100')
    root.lift()
    root.update()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    def capture():
        bounds = f'{root.winfo_rootx()},{root.winfo_rooty()},{root.winfo_width()},{root.winfo_height()}'
        subprocess.run(['/usr/sbin/screencapture', '-x', '-R', bounds, str(target)], check=True)
        root.quit()

    root.after(500, capture)
    root.after(5000, root.quit)
    root.mainloop()
    assert target.exists()


def test_mac_bundle_includes_current_code_and_executable_launcher(tmp_path):
    import importlib.util

    source = Path(__file__).resolve().parents[1] / 'scripts' / 'build_macos_app.py'
    spec = importlib.util.spec_from_file_location('build_macos_app', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = module.build(tmp_path / 'app.zip')
    with zipfile.ZipFile(output) as archive:
        prefix = 'Website to PDF.app/Contents/'
        metadata = plistlib.loads(archive.read(prefix + 'Info.plist'))
        assert metadata['CFBundleExecutable'] == 'website-to-pdf'
        executable = archive.getinfo(prefix + 'MacOS/website-to-pdf')
        assert (executable.external_attr >> 16) & 0o111
        assert prefix + 'Resources/website_to_pdf/gui.py' in archive.namelist()
        assert prefix + 'Resources/website_to_pdf/guide.py' in archive.namelist()
        assert archive.read(prefix + 'Resources/website_to_pdf/gui.py') == (
            source.parents[1] / 'src' / 'website_to_pdf' / 'gui.py').read_bytes()
