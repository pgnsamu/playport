#!/usr/bin/env python3
"""Measure a single negotiated session. The user controls Waze and reconnects between sessions."""
import argparse
import time
import subprocess
import sys
import os
from bench import LAB, read


def series(name, modes):
    start = read('server')
    if not start:
        raise SystemExit('Start PlayPort first')
    for _ in range(120):
        time.sleep(1)
        if read('server').get('frames', 0) > start['frames'] + 10:
            break
    else:
        raise SystemExit('Missing live stream 111')
    for mode in modes:
        trial = f'{mode}{name}'
        print(trial, flush=True)
        if mode == 'hw':
            subprocess.run(['gst-inspect-1.0', 'v4l2h264dec'], check=True, stdout=subprocess.DEVNULL)
        result = subprocess.run([sys.executable, '-u', 'cluster/trial.py', mode, trial], capture_output=True)
        if result.returncode and not (LAB / (trial+'.json')).exists():
            time.sleep(2)
            result = subprocess.run([sys.executable, '-u', 'cluster/trial.py', mode, trial], capture_output=True)
        if result.returncode:
            print(mode, 'failed', flush=True)
            continue
        summary = read(trial)['summary']
        print({k:summary[k] for k in ('seconds','frames_s','cpu','Mbit_s','valid')},flush=True)
        time.sleep(2)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('modes', nargs='+', choices=['none', 'hw', 'sw', 'chrome'])
    args = parser.parse_args()
    if not args.name.replace('-', '').isalnum():
        parser.error('Use a unique label with letters, digits or hyphens')
    series(args.name, args.modes)
