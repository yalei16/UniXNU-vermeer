#!/usr/bin/env python3
"""Stage device firmware that the shared sheng glue embeds during the kernel
archive step, before that step runs. The board's own firmware/ directory is
authoritative; .cache/firmware/ is where the builders look."""
import os
import shutil
from pathlib import Path

device = Path(os.environ['UNIXNU_DEVICE']) if os.environ.get('UNIXNU_DEVICE') else Path.cwd()
for name in ('nanosic', 'novatek', 'wcn7850'):
    source = device / 'firmware' / name
    if not source.is_dir():
        continue
    target = device / '.cache' / 'firmware' / name
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.is_file():
            shutil.copyfile(item, target / item.name)
    print(f'staged firmware: {source} -> {target}')
