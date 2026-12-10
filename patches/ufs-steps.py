"""IOLog checkpoints around NativeUfs's root-window publication wait.

The board log stops after "NativeUfs: published SystemOS": the publish thread never
reports the SystemOS media as ready. These checkpoints show whether it is stuck in
the IOKit media lookup or somewhere else.

    python3 patches/ufs-steps.py UniXNU/drivers/ShengUfs/NativeUfs.cpp
"""
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()


def insert_before(anchor, addition):
    global text
    if text.count(anchor) != 1:
        raise SystemExit(f'anchor not unique ({text.count(anchor)}): {anchor!r}')
    text = text.replace(anchor, addition + anchor)


def insert_after(anchor, addition):
    global text
    if text.count(anchor) != 1:
        raise SystemExit(f'anchor not unique ({text.count(anchor)}): {anchor!r}')
    text = text.replace(anchor, anchor + addition)


# wait(): named entry and per-tick result, so a thread stuck inside the lookup is visible.
insert_after('      gRootDiagnostic.publicationWindow = index;\n'
             '      bool ready = false;\n',
             '      IOLog ("ufs: wait enter window=%u uuid=%.36s\\n", index, uuid);\n')
insert_after('        ready = mediaWithUuidExists (uuid, device);\n',
             '        if (tick < 3) IOLog ("ufs: wait tick=%u ready=%d\\n", tick, (int)ready);\n')
# Breadcrumb: the board log stops right after tick 1, so prove whether IOSleep returns at all.
insert_after('        IOSleep (100);\n',
             '        if (tick == 1) panic ("ufs: sleep returned at tick %u", tick);\n')

# mediaWithUuidExists(): entry and exit, around the IOKit calls.
insert_after('  bool found = false;\n'
             '  if (matching && properties && wanted && properties->setObject ("UUID", wanted) &&\n'
             '      matching->setObject ("IOPropertyMatch", properties)) {\n',
             '    IOLog ("ufs: media lookup uuid=%.36s start\\n", uuid);\n')
insert_after('      iterator->release ();\n'
             '    }\n'
             '  }\n',
             '  IOLog ("ufs: media lookup uuid=%.36s found=%d\\n", uuid, (int)found);\n')

path.write_text(text)
print(f'{path}: {text.count("IOLog (\"ufs:")} checkpoints installed')
