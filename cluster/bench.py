#!/usr/bin/env python3
"""Measure a dedicated run. Counters are deltas, time comes from the monotonic clock."""
import argparse
import collections
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

LAB = Path(os.environ.get("CLUSTER_LAB", "build/lab")).resolve()
HZ = os.sysconf('SC_CLK_TCK')


def read(name):
    for _ in range(3):
        try:
            return json.loads((LAB / (name + '.json')).read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            time.sleep(.005)
    return {}


def cpu():
    result = {}
    for line in Path('/proc/stat').read_text().splitlines():
        if line.startswith('cpu'):
            name, *values = line.split()
            t = list(map(int, values[:8]))
            result[name] = (sum(t), t[3] + t[4])
    return result


def processes(roots):
    entries = {}
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            fields = path.read_text().rsplit(')', 1)[1].split()
            entries[int(path.parent.name)] = (int(fields[1]), int(fields[11]) + int(fields[12]), int(fields[21]))
        except (ValueError, OSError):
            continue
    groups = {}
    for pid, (parent, ticks, rss) in entries.items():
        current = pid
        while current in entries and current not in roots:
            current = entries[current][0]
        if current not in roots:
            continue
        try:
            lines = Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines()
            pss = next(int(line.split()[1]) for line in lines if line.startswith('Pss:'))
        except (OSError, StopIteration):
            pss = None
        groups[pid] = (roots[current], ticks, rss * os.sysconf('SC_PAGE_SIZE') / 1048576,
                       pss / 1024 if pss is not None else None)
    return groups


def gpu(groups):
    # The compositor and Chromium can share an fd. Count each DRM client only once.
    jobs = {}
    pids = set(groups)
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            if path.read_text().strip() == 'labwc':
                pids.add(int(path.parent.name))
        except OSError:
            pass
    for pid in pids:
        try:
            root = Path('/proc') / str(pid)
            for fd in (root / 'fd').iterdir():
                if not os.readlink(fd).startswith('/dev/dri/render'):
                    continue
                props = dict(line.split(':', 1) for line in (root / 'fdinfo' / fd.name).read_text().splitlines() if ':' in line)
                if props.get('drm-driver', '').strip() != 'v3d':
                    continue
                key = props['drm-client-id'].strip()
                jobs[key] = {k[11:]: int(v.split()[0]) for k,v in props.items() if k.startswith('drm-engine-') and v.endswith(' ns')}
        except (OSError, KeyError, ValueError):
            continue
    return jobs


def sample(roots, renderer):
    stats = read('server')
    extra = {} if renderer == 'off' else read(renderer)
    temp = int(Path('/sys/class/thermal/thermal_zone0/temp').read_text()) / 1000
    throttled = None
    try:
        throttled = subprocess.check_output(['vcgencmd', 'get_throttled'], text=True).strip().split('=')[-1]
    except (OSError, subprocess.SubprocessError):
        pass
    groups = processes(roots)
    return time.monotonic(), cpu(), groups, stats, extra, temp, throttled, gpu(groups)


def difference(a, b):
    dt = b[0] - a[0]
    row = dict(seconds=dt, celsius=b[5], throttled=b[6])
    for client in a[7].keys() & b[7].keys():
        for engine, ticks in b[7][client].items():
            field = 'gpu_' + engine
            row[field] = row.get(field, 0) + (ticks - a[7][client].get(engine, ticks)) / dt / 1e7
    for key, (total, idle) in b[1].items():
        change = total - a[1][key][0]
        if change:
            row[key] = 100 * (1 - (idle - a[1][key][1]) / change)
    for group in {p[0] for p in b[2].values()}:
        pids = [pid for pid, item in b[2].items() if item[0] == group]
        row[group + '_cpu'] = sum(b[2][pid][1] - a[2][pid][1] for pid in pids if pid in a[2]) * 100 / HZ / dt
        row[group + '_rss'] = sum(b[2][pid][2] for pid in pids)
        if all(b[2][pid][3] is not None for pid in pids):
            row[group + '_pss'] = sum(b[2][pid][3] for pid in pids)
    for index, keys in [(3, ['frames', 'bytes', 'drops', 'stops', 'connections']),
                        (4, ['received', 'decoded', 'drawn', 'raf', 'rendered', 'errors', 'disconnects', 'sinkDrops', 'decodeMs', 'drawMs'])]:
        for key in keys:
            if key in a[index] and key in b[index]:
                row[key] = b[index][key] - a[index][key]
        if 'queue' in b[index]:
            row['server_queue' if index == 3 else 'decoder_queue'] = b[index]['queue']
    return row


def measure(mode, warmup, duration, output):
    renderer = 'off' if mode == 'none' else ('chrome' if mode == 'chrome' else 'gst')
    roots = {read('server')['pid']: 'java'}
    if mode != 'none':
        roots[read(renderer)['pid']] = renderer
    for pid in roots:
        if not Path(f'/proc/{pid}').exists():
            raise SystemExit('Missing renderer/server process')
    time.sleep(warmup)
    first = previous = sample(roots, renderer)
    rows = []
    while previous[0] - first[0] < duration:
        time.sleep(max(.01, first[0] + len(rows) + 1 - time.monotonic()))
        current = sample(roots, renderer)
        if not current[3] or current[3]['pid'] not in roots or any(pid not in current[2] for pid in roots):
            raise SystemExit('Process or counters unavailable, repeat run')
        if mode != 'none' and current[4].get('pid') not in roots:
            raise SystemExit('Renderer changed, repeat run')
        rows.append(difference(previous, current))
        previous = current
    elapsed = previous[0] - first[0]
    summary = {'mode': mode, 'seconds': round(elapsed, 2), 'warmup': warmup}
    for key in sorted(set().union(*rows)):
        if key == 'throttled':
            summary[key] = sorted({str(r[key]) for r in rows})
            continue
        values = [r[key] for r in rows if key in r]
        if key in ['frames', 'bytes', 'received', 'decoded', 'drawn', 'raf', 'rendered']:
            summary[key + '_s'] = round(sum(values) / elapsed, 3)
        elif key in ['decodeMs', 'drawMs']:
            count = sum(r['decoded'] for r in rows)
            summary[key] = round(sum(values) / count, 3) if count else None
        elif key in ['drops', 'errors', 'stops', 'connections', 'disconnects', 'sinkDrops']:
            summary[key] = sum(values)
        elif key != 'seconds':
            summary[key] = round(statistics.mean(values), 2)
            summary[key + '_max'] = round(max(values), 2)
    summary['Mbit_s'] = round(summary['bytes_s'] * 8 / 1e6, 4)
    if mode != 'none':
        summary['renderer'] = previous[4]
    summary['valid'] = bool(summary['frames_s'] and not summary['stops'] and
                            (mode == 'none' or summary.get('decoded_s', 0) > 0 and
                             not summary.get('disconnects') and not summary.get('errors')))
    output.write_text(json.dumps(dict(summary=summary, samples=rows), indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['none', 'chrome', 'sw', 'hw'])
    parser.add_argument('--seconds', default=60, type=int)
    parser.add_argument('--warmup', default=15, type=int)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.seconds < 60 or args.warmup < 1:
        parser.error('warmup >= 1 and seconds >= 60')
    measure(args.mode, args.warmup, args.seconds, args.out or LAB / f'{args.mode}-{time.time_ns()}.json')
