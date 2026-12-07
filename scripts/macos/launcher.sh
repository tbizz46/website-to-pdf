#!/bin/bash
set -eu

resources="$(CDPATH= cd -- "$(dirname -- "$0")/../Resources" && pwd)"
export PYTHONPATH="$resources${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUNBUFFERED=1

# Finder does not activate Conda. Use the installed application environment directly.
for app_python in \
    "$HOME/opt/anaconda3/envs/website-to-pdf/bin/python" \
    "$HOME/anaconda3/envs/website-to-pdf/bin/python" \
    "$HOME/miniconda3/envs/website-to-pdf/bin/python" \
    "$HOME/opt/miniconda3/envs/website-to-pdf/bin/python" \
    "$HOME/miniforge3/envs/website-to-pdf/bin/python" \
    "/opt/anaconda3/envs/website-to-pdf/bin/python" \
    "/opt/miniconda3/envs/website-to-pdf/bin/python" \
    "/opt/homebrew/Caskroom/miniconda/base/envs/website-to-pdf/bin/python"; do
    if [ -x "$app_python" ]; then
        export PATH="$(dirname -- "$app_python"):$PATH"
        exec "$app_python" "$resources/launch.py"
    fi
done

/usr/bin/osascript -e 'display alert "Website to PDF" message "The website-to-pdf Python environment could not be found. This launcher uses the Conda environment installed when you set up the converter. See the included Read Me for details." as critical'
exit 1
