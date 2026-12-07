import argparse
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from website_to_pdf.fetch import ConversionError
from website_to_pdf.guide import guide_path
from website_to_pdf.maxroll import planner_id


def stop_conversion(process):
    if os.name == 'posix':
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        process.kill()
    process.communicate()


def main():
    parser = argparse.ArgumentParser(description="Convert a public webpage to a readable PDF.")
    parser.add_argument("url")
    parser.add_argument("-o", "--output", type=Path, default=Path("document.pdf"))
    parser.add_argument("--paper", choices=["A4", "Letter"], default="A4")
    parser.add_argument("--mode", choices=["auto", "article", "maxroll", "guide"], default="auto",
                        help="Auto-detect Maxroll Diablo IV planners and build guides (default: auto).")
    parser.add_argument("--timeout", type=int, default=240,
                        help="Overall conversion limit in seconds, including browser startup (240).")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error('--timeout must be a positive number of seconds.')
    args.output = args.output.expanduser().resolve()
    if args.output.exists():
        parser.exit(1, f"Output already exists: {args.output}. Choose another filename.\n")
    try:
        detected = planner_id(args.url)
        mode = ('maxroll' if detected else 'guide' if guide_path(args.url) else 'article') \
            if args.mode == 'auto' else args.mode
        if mode == 'maxroll' and not detected:
            raise ConversionError('Use an https://maxroll.gg/d4/planner/BUILD_ID URL.')
        if mode == 'guide' and not guide_path(args.url):
            raise ConversionError('Use an https://maxroll.gg/d4/build-guides/GUIDE URL.')
        messages = {'maxroll': 'Loading Maxroll build and capturing interactive details…',
                    'guide': 'Loading rendered Maxroll guide with images…',
                    'article': 'Loading webpage and creating PDF…'}
        print(messages[mode], file=sys.stderr, flush=True)
        command = [sys.executable, '-m', 'website_to_pdf.worker', args.url,
                   str(args.output), args.paper, mode]
        process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                   text=True, start_new_session=os.name == 'posix')
        try:
            stdout, stderr = process.communicate(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            stop_conversion(process)
            parser.exit(1, f'Conversion stopped after {args.timeout} seconds. No PDF was saved.\n')
        except KeyboardInterrupt:
            stop_conversion(process)
            parser.exit(130, 'Conversion cancelled.\n')
        if process.returncode:
            parser.exit(1, stderr)
        result = json.loads(stdout)
    except (ConversionError, OSError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Conversion failed: {exc}\n")
    for warning in result['warnings']:
        print(f'Note: {warning}', file=sys.stderr)
    print(f"Saved {result['title']}: {args.output}")


if __name__ == '__main__':
    main()

