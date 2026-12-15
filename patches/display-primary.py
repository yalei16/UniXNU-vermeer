"""Make the GOP framebuffer the primary display when the boot video reports depth/display 0.

The vermeer boot video (DarwinBoot BootVideo.h: base, display=1, rowBytes, width, height, depth=32) reaches XNU
with the display field 0 (initialize_screen logs d=00000000), so NativeLegacyDisplay::startHardware() computes
primary = (video.v_display == 1) == false. announcePoweredByFirmware() is then skipped, the display's state words
stay 0, and the compositor's selector 6 waits forever: [display state] d+5808 all zero, [scanout prepare] calls=0.
Treat a 32 bpp framebuffer (rowBytes == width*4) with display 0 as primary, and accept depth 0 for the same
framebuffer. Run from the checkout root:

    python3 device/patches/display-primary.py device/package/LegacyDisplayProbe.cpp \
        UniXNU/drivers/GopFramebuffer/NativeLegacyDisplay.cpp
"""
import sys
from pathlib import Path

DEPTH_OLD = [
    '!video.v_width || !video.v_height || video.v_depth!=32 || video.v_rotate ||',
    '!video.v_height || video.v_depth!=32',
]
DEPTH_NEW = [
    '!video.v_width || !video.v_height || (video.v_depth!=32 && !(video.v_depth==0 && video.v_rowBytes==(uint64_t)video.v_width*4)) || video.v_rotate ||',
    '!video.v_height || (video.v_depth!=32 && !(video.v_depth==0 && video.v_rowBytes==(uint64_t)video.v_width*4))',
]
PRIMARY_OLD = 'primary=video.v_display==1;'
PRIMARY_NEW = ('primary=(video.v_display==1) || (video.v_display==0 && '
               'video.v_rowBytes==(uint64_t)video.v_width*4);')

for arg in sys.argv[1:]:
    p = Path(arg)
    s = p.read_text(encoding='utf-8')
    edits = 0
    for old, new in zip(DEPTH_OLD, DEPTH_NEW):
        if old in s:
            if s.count(old) != 1:
                raise SystemExit(f'{arg}: ambiguous depth anchor ({s.count(old)}): {old[:50]!r}')
            s = s.replace(old, new)
            edits += 1
            break
    if s.count(PRIMARY_OLD) == 1:
        s = s.replace(PRIMARY_OLD, PRIMARY_NEW)
        edits += 1
    elif s.count(PRIMARY_OLD) != 0:
        raise SystemExit(f'{arg}: ambiguous primary anchor ({s.count(PRIMARY_OLD)})')
    if edits == 0:
        raise SystemExit(f'{arg}: no display anchor found')
    if 'v_depth!=32' in s and DEPTH_NEW[0] not in s and DEPTH_NEW[1] not in s:
        raise SystemExit(f'{arg}: depth anchor not patched')
    p.write_text(s, encoding='utf-8')
    print(f'{arg}: {edits} display patch(es) applied')
