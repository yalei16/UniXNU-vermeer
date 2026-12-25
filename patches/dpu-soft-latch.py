"""Confirm a pending direct-scanout latch without waiting for the 50 ms timeout.

NativeLegacyDisplay::latchTick keeps a flipped frame in flight while CTL_FLUSH still reads
pending.  The DPU 9.0 CTL_FLUSH bits read back non-zero on this board, so every direct flip
falls into the 50 ms timeout (20 FPS).  `gop-latch-us=<microseconds>` sets the confirmation
limit (default 50000 keeps the old behaviour); after that the frame is retired as if latched.
The software timeout also clears `pending`, so the retire reports a presentation timestamp
(instead of 0) and the period estimator / timed-present path observe the confirmation, and
the reported time is placed on the next armed software vsync boundary (vsyncNext) so it
matches the cadence WindowServer itself is driven by.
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
    "        uint64_t softConfirmTime=0;\n"
    "        if(pending && !late && !softDone){armLatchTimer(false);return;}\n"
    "        if(softDone){pending=false;"
    "softConfirmTime=(vsyncArmed && vsyncNext>latchNow && vsyncNext-latchNow<=vsyncInterval)?vsyncNext:0;}"
)
OLD_TIME = "        const uint64_t confirmedTime=pending?0:latchNow;\n"
NEW_TIME = "        const uint64_t confirmedTime=pending?0:(softConfirmTime?softConfirmTime:latchNow);\n"

if "gop-latch-us" in s:
    print(f"{p}: gop-latch-us already present")
else:
    if s.count(OLD) != 1:
        raise SystemExit(f"{p}: latchTick anchor count {s.count(OLD)}")
    if s.count(OLD_TIME) != 1:
        raise SystemExit(f"{p}: confirmedTime anchor count {s.count(OLD_TIME)}")
    s = s.replace(OLD, NEW, 1).replace(OLD_TIME, NEW_TIME, 1)
    p.write_text(s, encoding='utf-8')
    print(f"{p}: soft latch confirmation patched")
