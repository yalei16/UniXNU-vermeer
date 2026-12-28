"""Confirm a pending direct-scanout latch without waiting for the 50 ms timeout.

NativeLegacyDisplay::latchTick keeps a flipped frame in flight while CTL_FLUSH still reads
pending.  The DPU 9.0 CTL_FLUSH bits read back non-zero on this board, so every direct flip
falls into the 50 ms timeout (20 FPS).  `gop-latch-us=<microseconds>` sets the confirmation
limit (default 50000 keeps the old behaviour); after that the frame is retired as if latched.
The software timeout also clears `pending`, so the retire reports a presentation timestamp
(instead of 0) and the period estimator / timed-present path observe the confirmation.
"""
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text(encoding='utf-8')

OLD = (
    "        const bool late=ns>=50000000ull;\n"
    "        if(pending && !late){armLatchTimer(false);return;}"
)
NEW = (
    "        const bool late=ns>=50000000ull;\n"
    "        static uint64_t softLatchNs=0;\n"
    "        if(!softLatchNs){unsigned us=50000u;PE_parse_boot_argn(\"gop-latch-us\",&us,sizeof us);"
    "softLatchNs=(us>=2000u&&us<=50000u)?(uint64_t)us*1000ull:50000000ull;}\n"
    "        const bool softDone=pending && ns>=softLatchNs;\n"
    "        if(pending && !late && !softDone){armLatchTimer(false);return;}\n"
    "        if(softDone)pending=false;"
)

NEW_ANCHOR = (
    "        gpuTraceEvent(GpuTraceDisplayLatch,0,traceId(latchRequest),flush,ns,shownSlot,pendingSlot);\n"
)
SOFT_AFTER_PENDING = (
    "        static uint64_t softLatchNs=0;\n"
    "        if(!softLatchNs){unsigned us=50000u;PE_parse_boot_argn(\"gop-latch-us\",&us,sizeof us);"
    "softLatchNs=(us>=2000u&&us<=50000u)?(uint64_t)us*1000ull:50000000ull;}\n"
    "        if(pending && ns>=softLatchNs)pending=false;\n"
)

if "gop-latch-us" in s:
    print(f"{p}: gop-latch-us already present")
elif s.count(OLD) == 1:
    p.write_text(s.replace(OLD, NEW, 1), encoding='utf-8')
    print(f"{p}: soft latch confirmation patched (legacy latchTick)")
elif s.count(NEW_ANCHOR) == 1:
    p.write_text(s.replace(NEW_ANCHOR, SOFT_AFTER_PENDING + NEW_ANCHOR, 1), encoding='utf-8')
    print(f"{p}: soft latch confirmation patched (GopFramebuffer 526 latchTick)")
else:
    raise SystemExit(f"{p}: latchTick anchor count old={s.count(OLD)} new={s.count(NEW_ANCHOR)}")
