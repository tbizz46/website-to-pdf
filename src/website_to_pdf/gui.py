"""Small native desktop interface for the existing conversion engine."""

import html
import queue
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import unquote, urlsplit


def normalize_url(value):
    value = html.unescape(value).strip()
    markdown = re.fullmatch(r'\[[^\]]*\]\((https?://[^\s)]+)\)', value)
    if markdown:
        value = markdown.group(1)
    if len(value) > 1 and (value[0], value[-1]) in {("'", "'"), ('"', '"'), ('<', '>')}:
        value = value[1:-1].strip()
    if '://' not in value and '.' in value.split('/')[0] and ':' not in value:
        value = 'https://' + value
    try:
        parts = urlsplit(value)
        if (parts.scheme not in {'http', 'https'} or not parts.hostname
                or parts.username is not None or parts.password is not None
                or any(char.isspace() for char in value)):
            raise ValueError
        _ = parts.port
    except ValueError as exc:
        raise ValueError('Paste a website URL, such as https://example.com.') from exc
    return value


def suggested_name(url, directory):
    parts = urlsplit(url)
    name = unquote(parts.path.rstrip('/').split('/')[-1]) or parts.hostname or 'document'
    name = re.sub(r'[^A-Za-z0-9._-]+', '-', name).strip('.-')[:80] or 'document'
    name = re.sub(r'\.(html?|pdf)$', '', name, flags=re.IGNORECASE)
    if parts.fragment.isdigit():
        name += '-variant-' + parts.fragment
    candidate = directory / (name + '.pdf')
    number = 2
    while candidate.exists():
        candidate = directory / f'{name}-{number}.pdf'
        number += 1
    return candidate.name


class ConversionJob:
    """Stream CLI progress to the UI without blocking Tk's main thread."""

    def __init__(self, url, destination, paper, events):
        self.url = url
        self.destination = Path(destination)
        self.paper = paper
        self.events = events
        self.cancelled = threading.Event()
        self.process = None
        self.lock = threading.Lock()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            if self.process and self.process.poll() is None:
                try:
                    if sys.platform == 'win32':
                        self.process.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        self.process.send_signal(signal.SIGINT)
                except ProcessLookupError:
                    pass

    def run(self):
        lines = []
        try:
            options = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} \
                if sys.platform == 'win32' else {}
            with self.lock:
                if self.cancelled.is_set():
                    self.events.put(('cancelled',))
                    return
                self.process = subprocess.Popen([
                    sys.executable, '-u', '-m', 'website_to_pdf.cli', self.url,
                    '-o', str(self.destination), '--paper', self.paper,
                ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding='utf-8', errors='replace', **options)
            for line in self.process.stdout:
                line = line.strip()
                if line:
                    lines.append(line)
                    self.events.put(('progress', line))
            code = self.process.wait()
            if self.cancelled.is_set():
                # Publishing wins a close cancellation race: never hide a completed PDF.
                if code == 0 and self.destination.is_file():
                    self.events.put(('saved', self.destination, lines))
                else:
                    self.events.put(('cancelled',))
            elif code == 0 and self.destination.is_file():
                self.events.put(('saved', self.destination, lines))
            else:
                errors = [line for line in lines if line.startswith(('Conversion failed:',
                    'Conversion stopped', 'Output already exists:'))]
                message = errors[-1] if errors else (lines[-1] if lines else 'Please try again.')
                self.events.put(('error', message))
        except OSError as exc:
            self.events.put(('error', f'The converter could not start: {exc}'))


class PdfWindow:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        self.root.title('Website to PDF')
        self.root.geometry('720x520')
        self.root.minsize(700, 500)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        if sys.platform == 'darwin':
            self.root.tk.createcommand('tk::mac::Quit', self.close)
        self.root.bind('<Escape>', lambda event: self.cancel())
        self.events = queue.Queue()
        self.job = None
        self.saved_path = None
        self.closing = False
        self.url = tk.StringVar()
        self.paper = tk.StringVar(value='Letter')
        self.status = tk.StringVar(value='Ready to create your PDF.')
        self.location = tk.StringVar(value='You choose where the PDF is saved.')
        frame = ttk.Frame(root, padding=28)
        frame.grid(sticky='nsew')
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text='Website to PDF', font=('Helvetica', 24, 'bold')).grid(sticky='w')
        ttk.Label(frame, text='Paste a URL. Choose a location. Keep a readable PDF.').grid(
            row=1, sticky='w', pady=(6, 22))
        ttk.Label(frame, text='Website URL').grid(row=2, sticky='w', pady=(0, 6))
        self.entry = ttk.Entry(frame, textvariable=self.url, font=('Helvetica', 13))
        self.entry.grid(row=3, sticky='ew', ipady=5)
        self.entry.focus_set()
        self.entry.bind('<Return>', lambda event: self.save())
        settings = ttk.Frame(frame)
        settings.grid(row=4, sticky='ew', pady=16)
        ttk.Label(settings, text='Paper size').pack(side='left', padx=(0, 10))
        self.paper_choice = ttk.Combobox(settings, textvariable=self.paper,
                                         values=['Letter', 'A4'], state='readonly', width=10)
        self.paper_choice.pack(side='left')
        self.save_button = ttk.Button(settings, text='Save PDF…', command=self.save)
        self.save_button.pack(side='right')
        self.cancel_button = ttk.Button(settings, text='Cancel', command=self.cancel, state='disabled')
        self.cancel_button.pack(side='right', padx=8)
        self.progress = ttk.Progressbar(frame, mode='indeterminate')
        self.progress.grid(row=5, sticky='ew', pady=(0, 12))
        ttk.Label(frame, textvariable=self.status, wraplength=630).grid(row=6, sticky='w')
        ttk.Label(frame, textvariable=self.location, wraplength=630).grid(row=7, sticky='w', pady=(8, 14))
        actions = ttk.Frame(frame)
        actions.grid(row=8, sticky='w')
        self.open_button = ttk.Button(actions, text='Open PDF', command=self.open_pdf, state='disabled')
        self.open_button.pack(side='left')
        self.reveal_button = ttk.Button(actions, text='Show in Finder' if sys.platform == 'darwin'
            else 'Show folder', command=self.show_folder, state='disabled')
        self.reveal_button.pack(side='left', padx=8)
        self.notes_button = ttk.Button(actions, text='Export notes', command=self.show_notes, state='disabled')
        self.notes_button.pack(side='left')
        self.notes = []
        self.root.after(100, self.poll)

    def set_busy(self, busy):
        self.entry.configure(state='disabled' if busy else 'normal')
        self.paper_choice.configure(state='disabled' if busy else 'readonly')
        self.save_button.configure(state='disabled' if busy else 'normal')
        self.cancel_button.configure(state='normal' if busy else 'disabled')
        if busy:
            self.progress.start(12)
            for button in [self.open_button, self.reveal_button, self.notes_button]:
                button.configure(state='disabled')
        else:
            self.progress.stop()

    def save(self):
        from tkinter import filedialog, messagebox

        if self.job is not None:
            return
        try:
            url = normalize_url(self.url.get())
        except ValueError as exc:
            self.status.set(str(exc))
            self.entry.focus_set()
            return
        self.url.set(url)
        directory = Path.home() / 'Downloads'
        if not directory.is_dir():
            directory = Path.home()
        filename = filedialog.asksaveasfilename(parent=self.root, title='Save your PDF',
            initialdir=str(directory), initialfile=suggested_name(url, directory),
            defaultextension='.pdf', filetypes=[('PDF document', '*.pdf')], confirmoverwrite=False)
        if not filename:
            return
        destination = Path(filename).expanduser().resolve()
        if destination.suffix.lower() != '.pdf':
            destination = destination.with_suffix('.pdf')
        if destination.exists():
            messagebox.showinfo('Choose another filename',
                'That file already exists. Choose another name to keep your existing PDF.', parent=self.root)
            return
        self.saved_path = None
        self.notes = []
        self.location.set('Saving to: ' + str(destination))
        self.status.set('Starting conversion…')
        self.set_busy(True)
        self.job = ConversionJob(url, destination, self.paper.get(), self.events)
        self.job.start()

    def poll(self):
        from tkinter import messagebox

        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == 'progress':
                if not self.closing and not (self.job and self.job.cancelled.is_set()):
                    self.status.set(event[1])
                continue
            self.job = None
            self.set_busy(False)
            if kind == 'saved':
                self.saved_path = event[1]
                self.notes = [line[6:] for line in event[2] if line.startswith('Note: ')]
                self.status.set('PDF saved.' + (' See export notes for missing site assets.' if self.notes else ''))
                self.location.set(str(self.saved_path))
                self.open_button.configure(state='normal')
                self.reveal_button.configure(state='normal')
                self.notes_button.configure(state='normal' if self.notes else 'disabled')
            elif kind == 'cancelled':
                self.status.set('Conversion cancelled. You can try another URL.')
            elif kind == 'error':
                self.status.set('Could not create the PDF.')
                if not self.closing:
                    messagebox.showerror('Could not create PDF', event[1], parent=self.root)
            if self.closing:
                self.root.destroy()
                return
        self.root.after(100, self.poll)

    def cancel(self):
        if self.job:
            self.status.set('Cancelling…')
            self.cancel_button.configure(state='disabled')
            self.job.cancel()

    def close(self):
        if self.job:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()

    def show_notes(self):
        from tkinter import messagebox

        messagebox.showinfo('Export notes', '\n\n'.join(self.notes), parent=self.root)

    def open_pdf(self):
        self.open_saved(False)

    def show_folder(self):
        self.open_saved(True)

    def open_saved(self, reveal):
        import os
        from tkinter import messagebox

        if not self.saved_path or not self.saved_path.is_file():
            return
        try:
            if sys.platform == 'darwin':
                subprocess.Popen(['open', *(['-R'] if reveal else []), str(self.saved_path)])
            elif sys.platform == 'win32':
                if reveal:
                    subprocess.Popen(['explorer', '/select,', str(self.saved_path)])
                else:
                    os.startfile(str(self.saved_path))
            else:
                subprocess.Popen(['xdg-open', str(self.saved_path.parent if reveal else self.saved_path)])
        except OSError as exc:
            messagebox.showerror('Could not open file', str(exc), parent=self.root)


def main():
    import tkinter as tk

    root = tk.Tk()
    PdfWindow(root)
    root.mainloop()


if __name__ == '__main__':
    main()
