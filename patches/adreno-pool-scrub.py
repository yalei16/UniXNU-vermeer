"""Zero pool runs with plain stores: bzero's dc zva faults on the pool's Device/write-combined run mapping.

boot-91h panicked at _bzero+0x48 (dc zva, alignment fault) from NativeAdrenoPoolScrub+0x1f4 on the first
coherent BO served from the GPU pool. Pool pages live outside the kernel's DRAM window, so the run's
createMappingInTask(kernel_task, kIOMapWriteCombineCache) mapping is not Normal cacheable memory, and
dc zva raises an alignment fault there (the same Device-memory bzero fault recorded for orangepi5).
Zero the page-aligned run with volatile 64-bit stores and keep the dsb sy write barrier.

    python3 device/patches/adreno-pool-scrub.py UniXNU/drivers/Adreno740/NativeAdrenoCpu.cpp
"""
import sys
from pathlib import Path

OLD = '''        bzero(address,bytes);
        __asm__ volatile("dsb sy":::"memory");'''
NEW = '''        /* The run mapping can be Device/write-combined (pool pages are outside kernel DRAM): bzero's dc zva
         * raises an alignment fault there, so clear with plain 64-bit stores and one barrier. */
        volatile uint64_t *clear=static_cast<volatile uint64_t *>(address);
        for(size_t i=0;i<bytes/8;++i)clear[i]=0;
        __asm__ volatile("dsb sy":::"memory");'''

for arg in sys.argv[1:]:
    path = Path(arg)
    s = path.read_text(encoding='utf-8')
    if s.count(OLD) != 1:
        raise SystemExit(f'{arg}: scrub anchor count {s.count(OLD)}')
    s = s.replace(OLD, NEW, 1)
    path.write_text(s, encoding='utf-8')
    print(f'{arg}: pool scrub bzero edit applied')
