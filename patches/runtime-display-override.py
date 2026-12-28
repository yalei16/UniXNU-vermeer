"""Stage the K70 Display Override plist into the macOS runtime addon.

The addon is overlaid onto /Library at boot, so /Library/Displays/Contents/Resources/Overrides/
DisplayVendorID-610/DisplayProductID-19255 is present before WindowServer enumerates display modes.
This patch adds that data directory to core scripts/build-boot-runtime.py; the actual plist lives in
the device repo at assets/display-override/DisplayVendorID-610/DisplayProductID-19255.
"""
import sys
from pathlib import Path

ANCHOR = "        test_scripts = os.environ.get('UNIXNU_MACOS_TEST')\n"
BLOCK = """        if request.get('target') == 'macos27' and addon is not None:
            override_dir = Path(request['device']) / 'assets/display-override/DisplayVendorID-610'
            if (override_dir / 'DisplayProductID-19255').is_file():
                candidate = work / 'display-override-addon.bin'
                script('addon-add-dir.py', addon, candidate,
                       'Library/Displays/Contents/Resources/Overrides/DisplayVendorID-610', override_dir)
                addon = out / 'display-override-addon.bin'
                candidate.replace(addon)
"""

p = Path(sys.argv[1])
s = p.read_text(encoding='utf-8')
if 'display-override-addon.bin' in s:
    print(f'{p}: display override staging already present')
else:
    if s.count(ANCHOR) != 1:
        raise SystemExit(f'{p}: anchor count {s.count(ANCHOR)}')
    s = s.replace(ANCHOR, BLOCK + ANCHOR, 1)
    p.write_text(s, encoding='utf-8')
    print(f'{p}: display override staging patched')
