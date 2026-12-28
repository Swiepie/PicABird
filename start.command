#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! cmp -s requirements.txt .venv/ready.txt; then
    echo "Setting things up, this takes about a minute..."
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
        echo "Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/"
        exit 1
    }
    python3 -m venv .venv &&
        .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt &&
        { .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements-formats.txt ||
            echo "HEIC and RAW files do not work with this Python version. The rest of the app does."; } &&
        { .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements-recognition.txt &&
            .venv/bin/python -m tools.get_model ||
            echo "Bird recognition does not work with this Python version. The rest of the app does."; } &&
        cp requirements.txt .venv/ready.txt || { echo "Setting up failed. Are you online?"; exit 1; }
fi
# Otherwise macOS keeps the memory of the bird recognition with the app, also when it is done.
MallocLargeCache=0 .venv/bin/python run.py
