#!/usr/bin/env python3
"""Report device users by process name only, without collecting arguments or URLs."""
from pathlib import Path
import collections
import json
import os
import time

def inspect():
    active = collections.defaultdict(list)
    for entry in Path('/proc').glob('[0-9]*/comm'):
        try:
            name = entry.read_text().strip()
            if name not in ('chromium', 'chrome', 'python3', 'java'):
                continue
            for fd in (entry.parent / 'fd').iterdir():
                device = os.readlink(fd)
                if device.startswith(('/dev/video', '/dev/dri/')):
                    active[device].append([name, int(entry.parent.name)])
        except OSError:
            continue
    return dict(active)

if __name__ == '__main__':
    print(json.dumps(inspect()))
