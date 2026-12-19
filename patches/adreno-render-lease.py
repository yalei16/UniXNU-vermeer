"""Tell the sheng scheduler when a GPU submission starts from an active client thread.

The edge scheduler reserves Prime X3 for active GPU render work and steers WindowServer onto
A715 Gold cores; without a caller the 250 ms render lease in sheng-edge-prime-cpu.patch stays 0.
"""
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
if "sheng_sched_note_gpu_client_thread" in text:
    print("render lease hook already present")
    raise SystemExit(0)
anchor = 'extern "C" {volatile uint32_t native_adreno_submit_ibs[4];}'
decl = anchor + '\nextern "C" void sheng_sched_note_gpu_client_thread(void) __attribute__((weak_import));'
assert anchor in text, "Adreno submit counter anchor missing"
text = text.replace(anchor, decl, 1)
needle = (
    "IOReturn NativeAdrenoSubmit::submit(NativeAdrenoVm *vm,const NativeAdrenoSubmitBuffer *buffers,size_t count,\n"
    "    uint64_t queue,uint32_t *fence,const NativeAdrenoRingClock *clock,const NativeAdrenoSubmitManifest *manifest)\n"
    "{\n"
)
assert needle in text, "Adreno submit entry anchor missing"
text = text.replace(needle, needle + "    if (&sheng_sched_note_gpu_client_thread) sheng_sched_note_gpu_client_thread();\n", 1)
path.write_text(text)
print("render lease hook installed")
