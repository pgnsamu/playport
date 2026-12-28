#!/usr/bin/env python3
"""Run exactly one visible renderer and include its descendants in the measurement."""
from bench import LAB, measure, read
import argparse
import os
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument('mode', choices=['hw', 'sw', 'chrome', 'none'])
parser.add_argument('name')
args = parser.parse_args()
os.umask(0o077)
output = LAB / (args.name + '.json')
if output.exists():
    sys.exit('Use a new name for each measurement')
server = read('server')
if not server or not server['frames']:
    sys.exit('Waiting for stream 111')
if args.mode == 'none':
    measure('none', 15, 60, output)
    sys.exit(0)
chrome = args.mode == 'chrome'
kind = 'chrome' if chrome else 'gst'
cmd = ['node', 'cluster/chrome.cjs'] if chrome else ['python3', 'cluster/stream.py', args.mode]
old = read(kind)
process = subprocess.Popen(cmd)
try:
    for _ in range(120):
        if process.poll() is not None:
            sys.exit('Renderer stopped before warm-up')
        live = read(kind)
        if live.get('pid') != old.get('pid') and live.get('decoded', 0) > 0:
            print('active', kind, live.get('display', live.get('caps')), flush=True)
            break
        time.sleep(.25)
    else:
        sys.exit('No decoded frame in 30 seconds')
    measure(args.mode, 15, 60, output)
finally:
    if process.poll() is None:
        if chrome:
            (LAB / 'chrome.stop').touch()
        else:
            process.terminate()
        try:
            process.wait(6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
