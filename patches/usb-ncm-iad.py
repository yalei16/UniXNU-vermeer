#!/usr/bin/env python3
"""Add an Interface Association Descriptor to the iBridgeBringup USB device description.

Windows' in-box UsbNcm function driver only binds to a grouped NCM function (an Interface Association
Descriptor covering the NCM control and data interfaces).  Without it usbccgp creates MI_01 and MI_02 as
separate functions and the UsbNcm driver fails to start on the control interface alone.  IOUSBDeviceFamily's
IOUSBDeviceController::createUSBDevice already consumes a per-configuration ``InterfaceAssociation`` array
(FirstInterface/InterfaceCount/OverrideClass/OverrideSubClass/OverrideProtocol); the stock iBridgeBringup
personality simply does not carry one.  Inject it in the prelink metadata emitter so the generated kernel
collection's IOUSBDeviceFamily personality has it.

The macOS kernelcache is an MH_FILESET, so emit_prelink.py's fileset branch calls fileset_emit.py, whose
rebase_collection() builds the emitted _PrelinkInfoDictionary.

Run from the checkout root: python3 device/patches/usb-ncm-iad.py UniXNU/kits/XnuPrelink/fileset_emit.py
"""
import sys
from pathlib import Path

ANCHOR = "        retained.append(entry)\n"
MARKER = "iBridgeBringup NCM interface association"
INJECT = (
    "        if entry['CFBundleIdentifier'] == 'com.apple.iokit.IOUSBDeviceFamily':\n"
    "            # iBridgeBringup NCM interface association: group the NCM control and data interfaces\n"
    "            # (interfaces 1 and 2 after AppleUSBMux) as CDC NCM so Windows' UsbNcm driver binds.\n"
    "            description = entry['IOKitPersonalities']['Configuration-iBridgeBringup']['DeviceDescription']\n"
    "            description['ConfigurationDescriptors'][0]['InterfaceAssociation'] = [{\n"
    "                'Description': 'AppleUSBNCM',\n"
    "                'FirstInterface': 1,\n"
    "                'InterfaceCount': 2,\n"
    "                'OverrideClass': 2,\n"
    "                'OverrideSubClass': 13,\n"
    "                'OverrideProtocol': 0,\n"
    "            }]\n"
)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    path = Path(sys.argv[1])
    text = path.read_text(encoding='utf-8')
    if MARKER in text:
        print('usb-ncm-iad: already patched', path)
        return
    if text.count(ANCHOR) != 1:
        raise SystemExit('usb-ncm-iad: retained.append(entry) anchor not unique')
    text = text.replace(ANCHOR, INJECT + ANCHOR, 1)
    compile(text, str(path), 'exec')
    path.write_text(text, encoding='utf-8')
    print('usb-ncm-iad: patched', path)


if __name__ == '__main__':
    main()
