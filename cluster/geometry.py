#!/usr/bin/env python3
"""Measure a new browser profile against a loopback-only copy of the static UI."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import subprocess
import threading
from pathlib import Path


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(directory, action, frame=None):
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Static, directory=directory)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cmd = ['node', 'cluster/chrome.cjs', 'grid', f'http://127.0.0.1:{server.server_port}/', action]
        if frame:
            cmd.append(str(frame))
        try:
            subprocess.run(cmd, check=True, timeout=50)
        finally:
            server.shutdown()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--legacy', type=Path)
    parser.add_argument('--reference', type=Path)
    args = parser.parse_args()
    if args.legacy:
        check(args.legacy, 'legacy')
    check('build/cluster-web', 'reference' if args.reference else 'current', args.reference)
