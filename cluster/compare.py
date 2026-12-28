#!/usr/bin/env python3
"""Compare the exact same IDR using its pre-WebCodecs SHA-256, with no lossy transcoding."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import shutil


def compare(directory):
    meta = json.loads((directory / 'frame.json').read_text())
    with (directory / 'frames.csv').open() as source:
        rows = list(csv.DictReader(source))
    match = next((r for r in rows if r['sha256'] == meta['sha256'] and r['idr'] == '1'), None)
    if not match:
        raise ValueError('No matching IDR in recording, retry capture')
    with (directory / '111.h264').open('rb') as stream:
        stream.seek(int(match['offset']))
        data = stream.read(int(match['configuration_bytes']) + int(match['frame_bytes']))
    idr = directory / 'match.h264'
    if not data or len(data) != int(match['configuration_bytes']) + int(match['frame_bytes']):
        raise ValueError('Truncated capture')
    idr.write_bytes(data)
    for name, fmt in [('match.png', []), ('match.yuv', ['-f', 'rawvideo'])]:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', idr, '-frames:v', '1', *fmt, directory / name], check=True)
    stats = {'idr': match['sha256'], 'raw': meta['format'], 'count': len(rows)}
    seconds = (int(rows[-1]['arrival_ns']) - int(rows[0]['arrival_ns'])) / 1e9
    stats['fps'] = (len(rows)-1) / seconds
    stats['Mbit_s'] = sum(int(r['frame_bytes']) for r in rows[1:]) * 8 / seconds / 1e6
    width, height = meta['geometry']['bitmap']
    if meta['format'] in ['I420', 'NV12']:
        raw = (directory / 'webcodecs.raw').read_bytes()
        expected = (directory / 'match.yuv').read_bytes()
        def plane(i, w, h):
            layout = meta['planes'][i]
            start, stride = layout['offset'], layout['stride']
            return b''.join(raw[start+y*stride:start+y*stride+w] for y in range(h))
        y = plane(0, width, height)
        if meta['format'] == 'NV12':
            uv = plane(1, width, height//2)
            observed = y + uv[::2] + uv[1::2]
        else:
            observed = y + plane(1, width//2, height//2) + plane(2, width//2, height//2)
        if len(observed) != len(expected):
            raise ValueError('Decoded dimensions differ')
        stats['same_yuv'] = observed == expected
        stats['same_luma'] = y == expected[:len(y)]
        stats['mean_abs_luma'] = sum(abs(a-b) for a,b in zip(y,expected)) / len(y)
        reference = directory / 'reference.raw'
        if reference.is_file():
            stats['software_webcodecs_equal'] = reference.read_bytes() == expected
        hardware = directory / 'v4l2.raw'
        if hardware.is_file():
            stats['same_v4l2_luma'] = hardware.read_bytes()[:width*height] == expected[:width*height]
    from PIL import Image, ImageChops, ImageStat
    canvas = Image.open(directory / 'canvas.png').convert('RGB')
    chromium = Image.open(directory / 'chromium.png').convert('RGB')
    rgb = Image.open(directory / 'match.png').convert('RGB')
    if rgb.size != canvas.size:
        raise ValueError('Different display aspect ratios. Check SAR and cropping.')
    stats['ffmpeg_canvas_rgb_mae'] = ImageStat.Stat(ImageChops.difference(rgb, canvas)).mean
    x, y = (chromium.width-canvas.width)//2, (chromium.height-canvas.height)//2
    rect = meta['geometry']['rect']
    dpr = meta['geometry']['dpr']
    if x >= 0 and y >= 0 and canvas.size == (round(rect['width'] * dpr), round(rect['height'] * dpr)):
        crop = (width//5, height//5, width*4//5, height*4//5)
        portion = chromium.crop((x,y,x+canvas.width,y+canvas.height))
        diff = ImageChops.difference(portion.crop(crop), canvas.crop(crop))
        stats['inner_rgb_mae'] = ImageStat.Stat(diff).mean
    (directory / 'comparison.json').write_text(json.dumps(stats, indent=2))
    shutil.copyfile(Path(__file__).with_name('view.html'), directory / 'view.html')
    print(json.dumps(stats))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    compare(parser.parse_args().directory)
