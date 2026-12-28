"""Stage the K70 Display Override plist into the macOS runtime addon.

The addon is overlaid onto /Library at boot, so /Library/Displays/Contents/Resources/Overrides/
DisplayVendorID-610/DisplayProductID-4b37 (hex product id 0x4b37 = 19255) is present before
WindowServer enumerates display modes. This patch adds that data file to core
scripts/build-boot-runtime.py; the plist lives in the device repo at
assets/display-override/DisplayVendorID-610/DisplayProductID-4b37.
"""
import sys
from pathlib import Path

ANCHOR = "        test_scripts = os.environ.get('UNIXNU_MACOS_TEST')\n"
BLOCK = """        if request.get('target') == 'macos27' and addon is not None:
            override_src = Path(request['device']) / 'assets/display-override/DisplayVendorID-610/DisplayProductID-4b37'
            if override_src.is_file():
                override_dir = work / 'display-override' / 'DisplayVendorID-610'
                override_dir.mkdir(parents=True, exist_ok=True)
                (override_dir / override_src.name).write_bytes(override_src.read_bytes())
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
