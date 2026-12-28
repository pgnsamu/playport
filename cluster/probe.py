#!/usr/bin/env python3
"""Summarize negotiated streams and recover ingress rates from the monotonic timestamps."""
import csv
import json
import re
import statistics
from bench import LAB


def describe(folder):
    stream = json.loads((folder/'probe.json').read_text())['streams'][0]
    with (folder/'frames.csv').open() as source:
        frames = list(csv.DictReader(source))
    duration = (int(frames[-1]['arrival_ns']) - int(frames[0]['arrival_ns']))/1e9
    first = (folder/'headers.txt').read_text()
    def sps(key):
        value = re.search(r'\b' + key + r'\s+\S+ = (-?\d+)', first)
        return int(value[1]) if value else None
    bytes_au = [int(f['frame_bytes']) for f in frames[1:]]
    record = dict(capture=folder.name, width=stream['width'], height=stream['height'],
                  codec=stream['codec_name'], profile=stream['profile'], level=stream['level']/10,
                  pixel_format=stream['pix_fmt'], matrix=stream.get('color_space'), range=stream.get('color_range'),
                  sar=stream.get('sample_aspect_ratio','unspecified'), dar=stream.get('display_aspect_ratio','unspecified'),
                  fps=round((len(frames)-1)/duration,3), Mbit_s=round(sum(bytes_au)*8/duration/1e6,4),
                  seconds=round(duration,3), frames=len(frames), idr=sum(int(row['idr']) for row in frames),
                  pic_width_mbs_minus1=sps('pic_width_in_mbs_minus1'), pic_height_map_minus1=sps('pic_height_in_map_units_minus1'),
                  crop_bottom=sps('frame_crop_bottom_offset'), fps_signalled=sps('timing_info_present_flag'),
                  sps_id=sps('seq_parameter_set_id'), pps_id=sps('pic_parameter_set_id'),
                  sps_chroma=sps('chroma_format_idc'), pps_cabac=sps('entropy_coding_mode_flag'),
                  first_qp_delta=sps('slice_qp_delta'), mean_bytes=round(statistics.mean(bytes_au),1))
    return record


if __name__ == '__main__':
    rows = [describe(p.parent) for p in sorted(LAB.glob('*/probe.json')) if (p.parent/'headers.txt').is_file()]
    if rows:
        with (LAB/'streams.csv').open('w') as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        for row in rows:
            print(row['capture'], row['width'], row['height'], row['codec'], row['level'], row['fps'], row['Mbit_s'])
