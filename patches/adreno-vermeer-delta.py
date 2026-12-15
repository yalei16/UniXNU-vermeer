"""Switch the Adreno740 driver's GMU offsets from sheng's window base to vermeer's.

dts/vermeer.dts puts the GMU at 0x3d68000 (size 0x37000) instead of sheng's 0x3d6a000 (0x35000),
so the GPU->GMU delta is 0x68000, not 0x6a000. The GMU window byte offsets derived from the GPIO
register dwords (always-on counter 0x1f888, AHB fence status 0x23b13/0x23b14) all subtract that
delta. Run from the checkout root:

    python3 device/patches/adreno-vermeer-delta.py \
        UniXNU/drivers/Adreno740/NativeAdrenoTimer.cpp UniXNU/drivers/Adreno740/NativeAdrenoService.cpp
"""
import sys
from pathlib import Path

edits = {
    'NativeAdrenoTimer.cpp': [
        ('(0x1f888 << 2) - 0x6a000 = 0x14220', '(0x1f888 << 2) - 0x68000 = 0x16220'),
        ('TimerGmuLow = 0x14220,', 'TimerGmuLow = 0x16220,'),
        ('TimerGmuHigh = 0x14224,', 'TimerGmuHigh = 0x16224,'),
    ],
    'NativeAdrenoService.cpp': [
        ('0x23b14u*4u-0x6a000u', '0x23b14u*4u-0x68000u'),
        ('0x23b13u*4u-0x6a000u', '0x23b13u*4u-0x68000u'),
    ],
}
for arg in sys.argv[1:]:
    p = Path(arg)
    s = p.read_text(encoding='utf-8')
    pairs = edits.get(p.name)
    if not pairs:
        raise SystemExit(f'{arg}: no edit table for this file')
    for old, new in pairs:
        if s.count(old) != 1:
            raise SystemExit(f'{arg}: anchor count {s.count(old)}: {old!r}')
        s = s.replace(old, new)
    p.write_text(s, encoding='utf-8')
    print(f'{arg}: {len(pairs)} vermeer GMU delta edit(s) applied')
