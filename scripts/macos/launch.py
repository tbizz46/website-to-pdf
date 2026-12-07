"""Finder entry point, with native startup errors instead of a hidden traceback."""

import subprocess
import traceback
from pathlib import Path


def main():
    try:
        from website_to_pdf.gui import main as open_window

        open_window()
    except Exception:  # noqa: BLE001 - Surface any startup failure when there is no Terminal.
        log = Path.home() / 'Library' / 'Logs' / 'Website to PDF' / 'launcher.log'
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc())
        subprocess.run(['/usr/bin/osascript', '-e',
            ('on run argv\ndisplay alert "Website to PDF could not start" '
             'message (item 1 of argv) as critical\nend run'),
            ('The installed Python environment needs Tk and the converter dependencies. '
             f'Startup details were saved to {log}')], check=False)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
