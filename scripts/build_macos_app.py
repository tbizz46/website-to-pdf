"""Build a Finder-launchable app using the user's existing converter environment.

The app includes current application code, so downloading it requires no Git or
Terminal update. Python, dependencies, and Chromium remain in the installed Conda env.
"""

import argparse
import plistlib
import shutil
import tempfile
import zipfile
from pathlib import Path


def build(destination):
    project = Path(__file__).resolve().parents[1]
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='website-pdf-app-') as temporary:
        root = Path(temporary)
        contents = root / 'Website to PDF.app' / 'Contents'
        executable = contents / 'MacOS' / 'website-to-pdf'
        executable.parent.mkdir(parents=True)
        resources = contents / 'Resources'
        resources.mkdir()
        shutil.copyfile(project / 'scripts' / 'macos' / 'launcher.sh', executable)
        executable.chmod(0o755)
        shutil.copyfile(project / 'scripts' / 'macos' / 'launch.py', resources / 'launch.py')
        package = resources / 'website_to_pdf'
        package.mkdir()
        for source in (project / 'src' / 'website_to_pdf').glob('*.py'):
            shutil.copyfile(source, package / source.name)
        (contents / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleName': 'Website to PDF',
            'CFBundleDisplayName': 'Website to PDF',
            'CFBundleIdentifier': 'com.websitetopdf.desktop',
            'CFBundleExecutable': executable.name,
            'CFBundlePackageType': 'APPL',
            'CFBundleVersion': '1',
            'CFBundleShortVersionString': '0.1.0',
            'NSHighResolutionCapable': True,
        }))
        (root / 'Read Me.txt').write_text(
            'WEBSITE TO PDF\n\n'
            '1. Unzip this download.\n'
            '2. Move Website to PDF.app to Applications if you like.\n'
            '3. Double-click the app, paste a website URL, and click Save PDF.\n'
            '4. Choose where to save. When conversion finishes, click Open PDF.\n\n'
            'This app uses the website-to-pdf Conda environment and Chromium already '
            'installed on your Mac. It includes updated application code, so no '
            'Terminal or Git update is needed. It is a development launcher, not a '
            'self-contained or notarized installer for a new Mac.\n\n'
            'If macOS asks for permission to open it, use the normal Finder/Open or '
            'Privacy & Security flow for an app you downloaded.\n\n'
            'Maxroll D4 guides and planners include rendered diagrams and images. '
            'Other pages currently use readable text extraction. Videos remain links; '
            'missing site assets appear in Export notes. Existing PDFs are kept.\n\n'
            'Source: https://github.com/tbizz46/website-to-pdf\n')
        with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for source in sorted(root.rglob('*')):
                archive.write(source, source.relative_to(root))
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-o', '--output', type=Path, default=Path('dist/Website-to-PDF-Mac.zip'))
    print(build(parser.parse_args().output))
