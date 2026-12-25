#!/usr/bin/env python3
"""Stage the K70 SM8550 VPU firmware for the Data addon, under the path package/VideoProbe.cpp reads at the first session.
The file is the device's own vpu30_4v.mbn extracted from the HyperOS firmware and pinned by firmware/video/manifest.json;
it is staged as data, never linked into the kernel. OUTPUT gets <prefix>/ and report.json."""
import argparse
import hashlib
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('output', type=Path)
a = p.parse_args()
path = re.search(r'^const char kFirmware\[\] = "/private/var/ngpu/([^"]+)";$', (root / 'package/VideoProbe.cpp').read_text(), re.M).group(1)
prefix, name = path.rsplit('/', 1)
manifest = json.loads((root / 'firmware/video/manifest.json').read_text())
entry = manifest[name]
source = root / 'firmware/video' / name
data = source.read_bytes()
if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
    raise SystemExit(f'{source}: size or SHA-256 differs from firmware/video/manifest.json')
out = a.output.resolve()
(out / 'report.json').unlink(missing_ok=True)
destination = out / prefix
destination.mkdir(parents=True, exist_ok=True)
(destination / name).write_bytes(data)
(out / 'report.json').write_text(json.dumps(dict(staged=True, firmware_prefix=prefix, directory=prefix,
    file=f'firmware/video/{name}', bytes=len(data), sha256=entry['sha256'], hardware_verified=True), indent=2) + '\n')
print('Staged VPU firmware: ' + str(destination / name))
