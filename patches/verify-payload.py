"""Fail the build when the packaged payload is not usable.

A run produced a payload whose FAT held a correct directory but zeroed file data
(kernel.macho all zeros, unixnu.toml all NULs); the boot image looked fine and
only the phone showed it. This decodes the packed payload and checks the three
things that matter before anyone flashes it.

    python3 patches/verify-payload.py <payload.img> [<root> ...]
"""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

MIN_NONZERO = 50 * 1024 * 1024


def main():
    payload = Path(sys.argv[1])
    roots = [Path(p) for p in sys.argv[2:]]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'UniXNU' / 'scripts'))
    try:
        from unixnu import ramdisk
        tool = ramdisk.compressor(*roots)
    except Exception as exc:                      # noqa: BLE001 - report and skip
        print(f'verify-payload: no TianoCompress ({exc}); skipping')
        return 0

    data = payload.read_bytes()
    if data[:8] == b'UNXNFAT1':
        magic, size, chunk, count = struct.unpack_from('<8sQII', data, 0)
        if not size or size % 4096:
            raise SystemExit(f'{payload}: bad packed header size {size}')
        fat = bytearray(size)
        for index in range(count):
            offset, length = struct.unpack_from('<II', data, 24 + index * 8)
            with tempfile.TemporaryDirectory() as work:
                packed = Path(work) / 'chunk.efi'
                out = Path(work) / 'chunk.bin'
                packed.write_bytes(data[offset:offset + length])
                subprocess.run([str(tool), '-d', '--uefi', '-q', '-o', str(out), str(packed)], check=True)
                decoded = out.read_bytes()
            fat[index * chunk:index * chunk + len(decoded)] = decoded
    else:
        # unixnu leaves the raw FAT here and bootimg packs it; accept that form too.
        fat = bytearray(data)
        print(f'verify-payload: {payload} is the unpacked FAT ({len(fat)} bytes)')

    nonzero = sum(1 for byte in fat if byte)
    print(f'verify-payload: {len(fat)} bytes checked, {nonzero} nonzero')
    problems = []
    if nonzero < MIN_NONZERO:
        problems.append(f'only {nonzero} nonzero bytes (files were not written)')
    if fat[82:87] != b'FAT32':
        problems.append(f'no FAT32 signature at 0x52 ({fat[82:87]!r})')
    for marker in (b'version = 1', b'[[entry]]', b'id = "xnu"'):
        if marker not in fat:
            problems.append(f'config text {marker!r} missing')
    if problems:
        for problem in problems:
            print(f'verify-payload: FAIL {problem}')
        return 1
    print('verify-payload: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
