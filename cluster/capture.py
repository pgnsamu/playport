#!/usr/bin/env python3
"""Collect all five stages in one private directory, after renderer trials."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import time
from stream import LAB, capture
from compare import compare

parser = argparse.ArgumentParser()
parser.add_argument('destination', type=Path)
parser.add_argument('--seconds', default=18, type=int)
args = parser.parse_args()
os.umask(0o077)
dest = args.destination
if dest.exists():
    raise SystemExit('Specify an unused output path')
before = set(LAB.glob('web-*'))
chrome = subprocess.Popen(['node', 'cluster/chrome.cjs', 'capture'])
try:
    capture(dest, args.seconds)
    if chrome.wait(40):
        raise SystemExit('WebCodecs capture failed')
finally:
    if chrome.poll() is None:
        chrome.terminate()
        chrome.wait(8)
created = set(LAB.glob('web-*')) - before
if len(created) != 1:
    raise SystemExit('Expected one Chromium capture')
directory, = created
for file in directory.iterdir():
    shutil.move(file, dest / file.name)
directory.rmdir()
compare(dest)
