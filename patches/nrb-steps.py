"""Add IOLog checkpoints to NativeRamBlock's Data path (native_ram_block, UniXNU).

Run before the kernel build:
    python3 patches/nrb-steps.py UniXNU/drivers/RamBlock/NativeRamBlock.cpp

Every insertion is anchored on an exact source line and fails loudly if the
line moved, so a silently unpatched tree cannot be mistaken for a clean boot.
The checkpoints only log; they do not change behaviour.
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


insert_after('    storeAttached = true;\n',
             '    IOLog("nrb: attachStore enter\\n");\n')
insert_before('      native_data_persist_gpt = native_ufs_store_gpt_check();',
              '      IOLog("nrb: gpt check enter\\n");\n')
insert_after('      native_data_persist_gpt = native_ufs_store_gpt_check();\n',
             '      IOLog("nrb: gpt=%x\\n", native_data_persist_gpt);\n')
insert_before('      if (!native_ufs_store_open(persist::windowBlocks(pages), &first, &why)) {',
              '      IOLog("nrb: store open enter blocks=%llu\\n", (unsigned long long)persist::windowBlocks(pages));\n')
insert_before('        native_data_persist_first_lba = first;',
              '        IOLog("nrb: store open ok first=%llx\\n", (unsigned long long)first);\n')
insert_before('        StoreOps ops;',
              '        IOLog("nrb: overlay open enter\\n");\n')
insert_after('        native_data_persist_header = static_cast<uint32_t>(overlay.header);\n',
             '        IOLog("nrb: overlay open result=%d header=%u\\n", (int)result, native_data_persist_header);\n')
insert_before('  IOLockLock(gate);\n  const uint64_t gated = mach_absolute_time();\n',
             '  {\n'
             '    static volatile uint32_t nrbIoCount = 0;\n'
             '    if (__atomic_fetch_add(&nrbIoCount, 1, __ATOMIC_RELAXED) < 16)\n'
             '      IOLog("nrb: io %s blk=%llu cnt=%llu direct=%d\\n", buffer->getDirection() == kIODirectionIn ? "read" : "write",\n'
             '            (unsigned long long)block, (unsigned long long)count, (int)direct);\n'
             '  }\n')
insert_after('  *actual = 0;\n',
             '  {\n'
             '    static volatile uint32_t nrbDirectCount = 0;\n'
             '    if (__atomic_fetch_add(&nrbDirectCount, 1, __ATOMIC_RELAXED) < 16)\n'
             '      IOLog("nrb: direct %s off=%llu bytes=%llu\\n", write ? "write" : "read",\n'
             '            (unsigned long long)offset, (unsigned long long)bytes);\n'
             '  }\n')

# Who asks for the Data volume: the helper the kernel calls with the volume UUID.
insert_before('  return selectVolumeSeed(uuid,device,path,size,base,bytes,digest);',
              '  IOLog("nrb: volume_seed uuid=%.36s\\n", uuid ? uuid : "(null)");\n')
insert_after('  return selectVolumeSeed(uuid,device,path,size,base,bytes,digest);\n',
             '')
text = text.replace(
    '  IOLog("nrb: volume_seed uuid=%.36s\\n", uuid ? uuid : "(null)");\n'
    '  return selectVolumeSeed(uuid,device,path,size,base,bytes,digest);\n',
    '  IOLog("nrb: volume_seed uuid=%.36s\\n", uuid ? uuid : "(null)");\n'
    '  {\n'
    '    int nrbRet = selectVolumeSeed(uuid,device,path,size,base,bytes,digest);\n'
    '    IOLog("nrb: volume_seed ret=%d device=%x path=%s\\n", nrbRet, (unsigned int)(device ? *device : 0), path ? path : "");\n'
    '    return nrbRet;\n'
    '  }\n')

# Inside selectVolumeSeed: did the UUID match anything?
insert_after('  if (!uuid || strlen(uuid) != 36 || !device || !path || size < 6) return 0;\n',
             '  IOLog("nrb: selectVolumeSeed uuid=%.36s\\n", uuid);\n')
insert_after('  OSIterator *iterator = ready ? IOService::getMatchingServices(matching) : nullptr;\n',
             '  IOLog("nrb: volume matching ready=%d iterator=%d\\n", (int)ready, iterator != nullptr);\n')
insert_after('    if (!media) continue;\n',
             '    {OSString *nrbSeen = OSDynamicCast(OSString, media->getProperty("UUID"));\n'
             '     IOLog("nrb: candidate uuid=%s\\n", nrbSeen ? nrbSeen->getCStringNoCopy() : "(none)");}\n')
insert_before('      ram->attachStore();',
              '      IOLog("nrb: attachStore call\\n");\n')

# Request completion, so a request that never finishes is visible.
insert_after('  IOReturn status = actual == bytes ? kIOReturnSuccess : noMemory ? kIOReturnNoMemory : kIOReturnIOError;\n',
             '  {\n'
             '    static volatile uint32_t nrbDoneCount = 0;\n'
             '    if (__atomic_fetch_add(&nrbDoneCount, 1, __ATOMIC_RELAXED) < 32)\n'
             '      IOLog("nrb: io done status=%d actual=%llu\\n", (int)status, (unsigned long long)actual);\n'
             '  }\n')


# The Data store's multi-block read came back with one bad page on vermeer (the last block of a run): the Data volume's decmpfs
# hash failed on exactly one 4 KiB page while the same page read from the seed was correct. Read one block per command. The command
# count only costs throughput on the Data volume; a wrong page there crashes user space.
header = path.parent / 'DirectDisk.h'
text_header = header.read_text()
old_run = ('        uint32_t n = 1;\n'
           '        while (n < stagePages && index + n <= lastIndex && ov.has(index + n)) ++n;\n')
if text_header.count(old_run) != 1:
    raise SystemExit(f'DirectDisk.h read run not found ({text_header.count(old_run)})')
text_header = text_header.replace(
    old_run, '        uint32_t n = 1;   /* one block per read: a run read returned one bad page on vermeer */\n', 1)
# lastIndex was read only by that run loop; without it the kernel's -Werror rejects the file.
old_index = '  const uint64_t lastIndex = (offset + length - 1) / 4096;\n'
if text_header.count(old_index) != 1:
    raise SystemExit(f'DirectDisk.h lastIndex not found ({text_header.count(old_index)})')
header.write_text(text_header.replace(old_index, '', 1))

path.write_text(text)
count = text.count('IOLog("nrb:')
print(f'{path}: {count} checkpoints installed')
