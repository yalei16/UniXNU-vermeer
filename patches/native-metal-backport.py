#!/usr/bin/env python3
"""Retarget vermeer's pinned core runtime to build and package the mainline NativeMetal plugin.

The kernel driver (Adreno740 0bd6c5e) and GopFramebuffer already carry the NativeMetal ABI. Only
the userspace plugin build and the runtime addon switch from the deprecated AdrenoMetal/m2v
bridge to NativeMetal (AIR -> NIR -> IR3 -> PM4, no Vulkan/Turnip).
"""
import sys
from pathlib import Path

root = Path(sys.argv[1])
p = root / 'scripts/build-boot-runtime.py'
s = p.read_text(encoding='utf-8')

start = s.index('def build_plugin(target):')
end = s.index('\n\ndef build_boot_shims', start)
new_fn = '''def build_plugin(target):
    # Vermeer: mainline NativeMetal direct frontend for the 4 KiB K70 kernel (no m2v/Turnip).
    out = ROOT / 'build/native-metal-plugin-macos27'
    source = os.environ.get('NATIVE_METAL_DIR') or str(ROOT.parent / 'NativeMetal')
    pagesize = os.environ.get('UNIXNU_PAGE_SIZE', '4096')
    script('build-native-metal-plugin.py', '--target', 'macos27',
           '--out', out / 'NativeAdrenoMetal.bundle', '--source', source,
           '--pagesize', str(pagesize), '--no-seed-cache')
    return out
'''
s = s[:start] + new_fn + s[end:]

old_prime = "prime_list = make_prime_list(request, work, mount) if request['target'] == 'macos27' else None"
new_prime = "prime_list = None  # NativeMetal compiles AIR->IR3 directly; the m2v priming inventory does not apply."
assert old_prime in s, 'prime list anchor missing'
s = s.replace(old_prime, new_prime, 1)

old_prefix = "                    if request['target'] == 'macos27':\n                        extra += ['--prefix', 'GPUBundles']"
new_prefix = "                    if request['target'] == 'macos27':\n                        extra += ['--prefix', 'GPUBundles', '--allow-no-shader-cache']"
assert old_prefix in s, 'GPUBundles anchor missing'
s = s.replace(old_prefix, new_prefix, 1)

p.write_text(s, encoding='utf-8')
print('native-metal runtime backport applied', p)
