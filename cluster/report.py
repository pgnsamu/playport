#!/usr/bin/env python3
"""Publish numeric results only. Frame files, viewer links, and user settings stay private."""
import csv
import json
import re
from pathlib import Path
from bench import LAB

ORDER = {'none':0, 'chrome':1, 'sw':2, 'hw':3}
LABEL = {'none':'Java', 'chrome':'Chromium', 'sw':'Gst SW', 'hw':'Gst HW'}


def summaries():
    for path in LAB.glob('*.json'):
        m = re.fullmatch(r'(none|base|chrome|sw|hw)(\d{4})(.*)', path.stem)
        if not m:
            continue
        data = json.loads(path.read_text())
        s = data['summary']
        if s['seconds'] < 60:
            continue
        mode = s['mode']
        target = int(m[2])
        renderer = s.pop('renderer', {})
        variant = m[3]
        probe = LAB / ('r' + str(target) + variant) / 'probe.json'
        if target == 1080 and not variant:
            probe = LAB / 'video1080/probe.json'
        stream = json.loads(probe.read_text())['streams'][0] if probe.exists() else {}
        width = stream.get('width')
        height = stream.get('height')
        row = dict(run=path.stem, requested=target, actual=width, height=height, level=stream.get('level'), **s)
        row['expected_fps'] = 30
        row['advertised_mm'] = int(variant[2:]) if variant.startswith('mm') else 127
        row['decoder'] = renderer.get('decoder', {}).get('kVideoDecoderName') if mode == 'chrome' else renderer.get('decoder')
        if mode == 'chrome':
            row['frame_size'] = renderer.get('display')
            row['max_queue_session'] = renderer.get('maxQueue')
        if mode in ('sw','hw'):
            row['frame_size'] = 'x'.join(re.findall(r'(?:width|height)=\(int\)(\d+)',renderer.get('caps',''))[:2])
            row['dmabuf'] = 'DMABuf' in renderer.get('caps', '')
        row['renderer_cpu'] = s.get('chrome_cpu', s.get('gst_cpu'))
        row['renderer_pss'] = s.get('chrome_pss', s.get('gst_pss'))
        row['renderer_rss'] = s.get('chrome_rss', s.get('gst_rss'))
        row['measure'] = s.get('raf_s') if mode == 'chrome' else s.get('rendered_s')
        if mode != 'none' and (not row['measure'] or not row['decoder']):
            row['valid'] = False
        if mode == 'chrome':
            row['drawn_minus_raf'] = round((s['drawn_s'] - row['measure'])*s['seconds'])
            row['outstanding_delta'] = round((s['received_s'] - s['decoded_s'])*s['seconds'])
        row['clean'] = row['valid'] and not any(s.get(field) for field in ('drops','sinkDrops','stops','connections'))
        yield row


def format_value(value, n=2):
    if value is None:
        return '—'
    return f'{value:.{n}f}'


def report():
    records = sorted(summaries(),key=lambda r:(r['requested'], ORDER[r['mode']], r['run']))
    if not records:
        raise SystemExit('No complete samples')
    with (LAB/'results.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted(set().union(*records)))
        writer.writeheader()
        writer.writerows(records)
    lines = [
        '# PlayPort · Misure sul Raspberry Pi 4',
        '',
        'Le sessioni sono in diretta. Bitrate, cadenza dell’iPhone e contenuto della mappa variano tra le prove.',
        'La CPU totale è la frazione occupata dei quattro core. La CPU per processo usa 100% per ogni core.',
        'Nel CSV le unità della memoria sono MiB. Il PSS ripartisce le pagine condivise tra i processi.',
        '',
        '| Prova | Pixel 111 | Decoder | CPU media / picco % | CPU Java / renderer % | PSS renderer | Mbit/s | Ingresso / decodifica / uscita fps | ms | Scarti IPC / sink | Temp. max °C |',
        '|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for row in records:
        def fmt(key, digits=2):
            return format_value(row.get(key),digits)
        name = row['run'] + ('' if row['valid'] else ' ⚠')
        lines.append(f"| {name} | {row['actual'] or '—'} | {row['decoder'] or '—'} | "
                     f"{fmt('cpu')} / {fmt('cpu_max')} | {fmt('java_cpu')} / {fmt('renderer_cpu')} | "
                     f"{fmt('renderer_pss',1)} | {fmt('Mbit_s',3)} | {fmt('frames_s')} / {fmt('decoded_s')} / "
                     f"{fmt('measure')} | {fmt('decodeMs')} | {row['drops']} / {row.get('sinkDrops','—')} | {fmt('celsius_max',1)} |")
    lines += [
        '',
        'L’uscita Chromium conta le opportunità di presentazione requestAnimationFrame con disegni nuovi. '
        'GStreamer riporta i buffer renderizzati dal sink Wayland. La scansione del pannello resta fuori da questi contatori.',
        'I millisecondi comprendono la coda e la decodifica. Chromium parte dal messaggio nel browser, GStreamer dal callback Java. '
        'La colonna misura intervalli diversi. Il CSV riporta anche il tempo della chiamata drawImage, le code, i core e il throttling.',
        'Una velocità di uscita leggermente superiore a quella di ingresso può dipendere dalle code ai confini della finestra '
        'e dal campionamento dei contatori ogni 500 ms. I file JSON conservano i campioni da un secondo.',
        'Le colonne gpu_* mostrano il tempo per motore V3D in percentuale sul tempo di parete, misurato via DRM fdinfo. '
        'Il perimetro comprende labwc e i processi leggibili della prova. Queste colonne non misurano il blocco video V4L2.',
    ]
    (LAB/'results.md').write_text('\n'.join(lines)+'\n')
    print(len(records), 'runs,', sum(r['valid'] for r in records), 'with complete counters')


if __name__ == '__main__':
    report()
