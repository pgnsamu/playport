#!/usr/bin/env python3
"""Read only local type 111 access units. The monotonic timestamp marks Java ingress."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

LAB = Path(os.environ.get('CLUSTER_LAB', 'build/lab')).resolve()
START = b'\x00\x00\x00\x01'


def parameter_sets(record):
    if len(record) < 7 or record[0] != 1:
        raise ValueError('Expected avcC')
    pos = 6
    result = []
    for kind in (7, 8):
        if kind == 7:
            count = record[5] & 31
        else:
            count = record[pos]
            pos += 1
        if not count:
            raise ValueError('Missing SPS/PPS')
        for _ in range(count):
            size = int.from_bytes(record[pos:pos+2], 'big')
            pos += 2
            nal = record[pos:pos+size]
            if not nal or len(nal) != size or nal[0] & 31 != kind:
                raise ValueError('Invalid parameter set')
            result.append(START + nal)
            pos += size
    return b''.join(result)


def packets():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(15)
        sock.connect(str(LAB / '111.sock'))
        with sock.makefile('rb') as reader:
            def read(n):
                data = reader.read(n)
                if len(data) != n:
                    raise EOFError('Short packet')
                return data
            while True:
                timestamp, setup, length = struct.unpack('>QII', read(16))
                if setup > 1048576 or not 0 < length <= 8388608:
                    raise ValueError('Invalid packet length')
                yield timestamp, read(setup), read(length)


def capture(directory, seconds):
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = directory / '111.h264'
    start = None
    with path.open('xb') as output, (directory / 'frames.csv').open('x') as table:
        table.write('arrival_ns,offset,configuration_bytes,frame_bytes,idr,sha256\n')
        for timestamp, config, data in packets():
            if start is None:
                if not config:
                    continue
                start = timestamp
                (directory / '111.avcc').write_bytes(config)
            prefix = parameter_sets(config) if config else b''
            table.write(f'{timestamp},{output.tell()},{len(prefix)},{len(data)},{int(bool(config))},{hashlib.sha256(data).hexdigest()}\n')
            output.write(prefix)
            output.write(data)
            if timestamp - start >= seconds * 1e9:
                break
    probe = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path])
    (directory / 'probe.json').write_bytes(probe)
    subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-frames:v', '1', directory / 'ffmpeg.png'], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-frames:v', '1', '-f', 'rawvideo', directory / 'ffmpeg.yuv'], check=True)
    with (directory / 'headers.txt').open('w') as log:
        subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c:v', 'copy', '-bsf:v', 'trace_headers',
                        '-frames:v', '1', '-f', 'null', '-'], stderr=log, check=True)
    print(json.loads(probe)['streams'][0])


def play(mode, sink, fixture=None):
    # Allow distribution packages or a private extraction in the ignored build directory.
    local = Path('build/gst/usr/lib/aarch64-linux-gnu/girepository-1.0').resolve()
    if local.is_dir() and 'GI_TYPELIB_PATH' not in os.environ:
        os.environ['GI_TYPELIB_PATH'] = str(local)
    import gi
    gi.require_version('Gst', '1.0')
    gi.require_version('GstApp', '1.0')
    from gi.repository import Gst, GstApp
    Gst.init(None)
    decoder = 'avdec_h264' if mode == 'sw' else 'v4l2h264dec'
    if not Gst.ElementFactory.find(decoder):
        raise SystemExit(f'{decoder} unavailable')
    sink_desc = {'wayland': 'waylandsink fullscreen=true', 'gl': 'glimagesink', 'fake': 'fakesink'}[sink]
    if mode == 'sw' and sink == 'wayland':
        sink_desc = 'videoconvert ! waylandsink fullscreen=true'
    pipeline = Gst.parse_launch(
        'appsrc name=src is-live=true format=time block=true max-buffers=3 max-bytes=0 '
        'caps=video/x-h264,stream-format=byte-stream,alignment=au ! h264parse ! '
        + decoder + ' name=decoder ! ' + sink_desc + ' name=screen sync=false')
    src = pipeline.get_by_name('src')
    dec = pipeline.get_by_name('decoder')
    target = pipeline.get_by_name('screen')
    bus = pipeline.get_bus()
    stats = dict(pid=os.getpid(), decoder=decoder, sink=sink, received=0, decoded=0, errors=0, decodeMs=0)
    times = {}

    def decoded(pad, info):
        buf = info.get_buffer()
        stats['decoded'] += 1
        arrival = times.pop(buf.pts, None)
        if arrival is not None:
            stats['decodeMs'] += (time.monotonic_ns() - arrival) / 1e6
        if 'caps' not in stats:
            stats['caps'] = pad.get_current_caps().to_string()
        return Gst.PadProbeReturn.OK

    dec.get_static_pad('src').add_probe(Gst.PadProbeType.BUFFER, decoded)

    def publish():
        caps = target.get_static_pad('sink').get_current_caps()
        if caps:
            stats['sinkCaps'] = caps.to_string()
        stats['queue'] = src.get_property('current-level-buffers')
        if target.find_property('stats'):
            values = target.get_property('stats')
            stats['rendered'] = values.get_value('rendered')
            stats['sinkDrops'] = values.get_value('dropped')
        path = LAB / 'gst.tmp'
        path.write_text(json.dumps(stats))
        path.replace(LAB / 'gst.json')

    pipeline.set_state(Gst.State.PLAYING)
    last = 0
    try:
        for timestamp, config, data in fixture if fixture is not None else packets():
            message = bus.pop_filtered(Gst.MessageType.ERROR)
            if message:
                raise RuntimeError(message.parse_error()[0].message)
            au = parameter_sets(config) + data if config else data
            buf = Gst.Buffer.new_allocate(None, len(au), None)
            buf.fill(0, au)
            buf.pts = buf.dts = max(0, timestamp - pipeline.get_base_time())
            if len(times) >= 128:
                del times[next(iter(times))]
            times[buf.pts] = timestamp
            stats['received'] += 1
            if src.emit('push-buffer', buf) != Gst.FlowReturn.OK:
                raise RuntimeError('GStreamer stopped accepting frames')
            if time.monotonic() - last >= .5:
                publish()
                last = time.monotonic()
        src.emit('end-of-stream')
        result = bus.timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if not result or result.type == Gst.MessageType.ERROR:
            raise RuntimeError('Pipeline failed to drain')
    finally:
        publish()
        pipeline.set_state(Gst.State.NULL)
    return stats


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['sw', 'hw', 'capture'])
    parser.add_argument('--sink', choices=['wayland', 'gl', 'fake'], default='wayland')
    parser.add_argument('--seconds', default=6, type=float)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.mode == 'capture':
        capture(args.out or LAB / f'capture-{time.time_ns()}', args.seconds)
    else:
        while True:
            try:
                play(args.mode, args.sink)
            except (OSError, EOFError):
                time.sleep(1)
