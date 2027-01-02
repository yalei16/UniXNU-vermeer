#!/usr/bin/env python3
"""Copy board extra_file entries into the UniXNU payload FAT volume.

board.toml [payload] extra_file is an array of {source, dest, encoding}; source is
relative to the device repository, dest is relative to the payload FAT root, and
encoding is raw or xz (decompressed before mcopy).
"""
import sys
from pathlib import Path

ANCHOR = "    if data:\n        shutil.copyfile(data, payloads / 'scratch-data.img')\n"
BLOCK = """    extra_files = spec.get('extra_file') or []
    if not isinstance(extra_files, list):
        raise Error('board.toml [payload] extra_file must be an array of tables')
    for item in extra_files:
        source = Path(item['source'])
        dest = Path(item['dest'])
        if source.is_absolute() or dest.is_absolute() or '..' in source.parts or '..' in dest.parts:
            raise Error('payload extra_file paths must stay relative')
        src = ctx.device / source
        if not src.is_file():
            raise Error(f'payload extra_file missing: {src}')
        target = stage / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        encoding = item.get('encoding', 'raw')
        if encoding == 'xz':
            import lzma
            target.write_bytes(lzma.decompress(src.read_bytes()))
        elif encoding == 'raw':
            shutil.copyfile(src, target)
        else:
            raise Error(f'unsupported payload extra_file encoding: {encoding}')
"""

p = Path(sys.argv[1])
s = p.read_text(encoding='utf-8')
if 'payload extra_file' in s:
    print(f'{p}: payload extra_file support already present')
else:
    if s.count(ANCHOR) != 1:
        raise SystemExit(f'{p}: payload scratch-data anchor count {s.count(ANCHOR)}')
    p.write_text(s.replace(ANCHOR, ANCHOR + BLOCK, 1), encoding='utf-8')
    print(f'{p}: payload extra_file support added')
