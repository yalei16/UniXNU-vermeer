#!/usr/bin/env python3
"""Power-key display blank in NativeLegacyDisplay.

The K70 (vermeer) has no controllable backlight (AppleARMBacklight runs with
backlight=2, publishing only).  The power key therefore blanks the scanout in
the display driver itself: the last frame is kept in a small kernel buffer,
the boot framebuffer is filled black, and while blanked incoming compositor
swaps are completed without copying.  A second press restores the saved frame.
No WindowServer display-sleep notification is sent, so loginwindow does not
lock the keybag-less session.
"""
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text(encoding="utf-8")


def sub(old, new):
    global s
    assert old in s, old[:100]
    s = s.replace(old, new, 1)


MARK = "nativeLegacyPowerBlanked"
if MARK not in s:
    sub(
        "static IOLock *gSnapshotLock=nullptr;\n",
        "static IOLock *gSnapshotLock=nullptr;\n"
        "// Power-key blank: 1 while the scanout is blacked out; the saved frame is restored on unblank.\n"
        "static volatile uint32_t nativeLegacyPowerBlanked=0;\n"
        "static volatile uint32_t nativeLegacyPowerBlankDpu=0;\n"
        "static uint8_t *nativeLegacyPowerBlankBackup=nullptr;\n"
        "static uint64_t nativeLegacyPowerBlankBytes=0;\n"
        "static NativeLegacyDisplay *nativeLegacyPowerBlankDisplay=nullptr;\n"
        "static void nativeLegacyPowerBlankCopy(volatile uint8_t *dst,volatile const uint8_t *src,uint64_t n) {\n"
        "    uint64_t i=0;\n"
        "    for(;i+8<=n;i+=8)*reinterpret_cast<volatile uint64_t *>(dst+i)=*reinterpret_cast<volatile const uint64_t *>(src+i);\n"
        "    for(;i<n;++i)dst[i]=src[i];\n"
        "}\n",
    )
    # Keep the display pointer once the primary service is up (startDisplay logs this after the parent start; also set it here).
    sub(
        "                valid=native_legacy_gop_mapping_observed(this,bootMapping,width,height);\n",
        "                valid=native_legacy_gop_mapping_observed(this,bootMapping,width,height);\n"
        "                if(valid && primary)__atomic_store_n(&nativeLegacyPowerBlankDisplay,this,__ATOMIC_RELEASE);\n",
    )
    old_log = "        IOLog(\"NativeLegacyDisplay: startDisplay primary=%d bootMapping=%d\\n\", primary?1:0, bootMapping!=nullptr);\n"
    new_log = "        if(primary && bootMapping)announcePoweredByFirmware();\n"
    if old_log in s:
        sub(old_log, old_log + "        if(primary)__atomic_store_n(&nativeLegacyPowerBlankDisplay,this,__ATOMIC_RELEASE);\n")
    else:
        sub(new_log, new_log + "        if(primary)__atomic_store_n(&nativeLegacyPowerBlankDisplay,this,__ATOMIC_RELEASE);\n")
    # Helpers on the display work loop; these don't change the class layout/vtable.
    helper_anchor = "    // Called by the GPU client's completion (any thread): the swap is finished on the framebuffer's work loop.\n"
    assert s.count(helper_anchor) == 1
    sub(
        helper_anchor,
        "    void fillPowerBlank() {\n"
        "        if(!primary || !bootMapping)return;\n"
        "        PE_Video v={};uint32_t w=0,h=0;getDisplayDimensions(&w,&h);\n"
        "        if(PE_current_console(&v) || v.v_baseAddr!=bootMapping->getPhysicalAddress() || v.v_width!=w || v.v_height!=h || v.v_depth!=32 || v.v_rotate ||\n"
        "           !native_legacy_surface_bounds(w,h,v.v_rowBytes,bootMapping->getLength(),bootMapping->getLength()))return;\n"
        "        native_legacy_fill_pixels(reinterpret_cast<volatile void *>(bootMapping->getVirtualAddress()),bootMapping->getLength(),v.v_rowBytes,w,h,0xff000000U);\n"
        "        __asm__ volatile(\"dsb sy\" ::: \"memory\");shadowValid=false;\n"
        "    }\n"
        "    // Runs on the work loop only, so it is serialized with kickOnce and the GPU completion callback.\n"
        "    void applyPowerBlank() {\n"
        "        if(!primary || !bootMapping)return;\n"
        "        const uint64_t len=bootMapping->getLength();\n"
        "        const uint32_t blanked=!__atomic_load_n(&nativeLegacyPowerBlanked,__ATOMIC_ACQUIRE);\n"
        "        __atomic_store_n(&nativeLegacyPowerBlanked,blanked,__ATOMIC_RELEASE);\n"
        "        const NativeDpuBackendOps *ops=__atomic_load_n(&gDpuBackendOps,__ATOMIC_ACQUIRE);\n"
        "        const bool dpuBlank=backendActive && ops && ops->blank;\n"
        "        if(blanked) {\n"
        "            __atomic_store_n(&native_legacy_panel_off,1u,__ATOMIC_RELEASE);\n"
        "            if(dpuBlank) {\n"
        "                __atomic_store_n(&nativeLegacyPowerBlankDpu,1u,__ATOMIC_RELEASE);\n"
        "                (void)ops->blank(ops->context,true);shadowValid=false;\n"
        "                IOLog(\"sheng display: power key blanks the panel (dpu)\\n\");\n"
        "                return;\n"
        "            }\n"
        "            __atomic_store_n(&nativeLegacyPowerBlankDpu,0u,__ATOMIC_RELEASE);\n"
        "            if(!nativeLegacyPowerBlankBackup || nativeLegacyPowerBlankBytes<len) {\n"
        "                nativeLegacyPowerBlankBackup=static_cast<uint8_t *>(IOMallocAligned(static_cast<vm_size_t>(len),16384));\n"
        "                nativeLegacyPowerBlankBytes=nativeLegacyPowerBlankBackup?len:0;\n"
        "            }\n"
        "            if(!nativeLegacyPowerBlankBackup) {\n"
        "                __atomic_store_n(&nativeLegacyPowerBlanked,0,__ATOMIC_RELEASE);\n"
        "                __atomic_store_n(&native_legacy_panel_off,0u,__ATOMIC_RELEASE);\n"
        "                IOLog(\"sheng display: power blank allocation failed\\n\");return;\n"
        "            }\n"
        "            nativeLegacyPowerBlankCopy(nativeLegacyPowerBlankBackup,\n"
        "                reinterpret_cast<volatile const uint8_t *>(bootMapping->getVirtualAddress()),len);\n"
        "            fillPowerBlank();\n"
        "            IOLog(\"sheng display: power key blanks the panel\\n\");\n"
        "        } else {\n"
        "            __atomic_store_n(&native_legacy_panel_off,0u,__ATOMIC_RELEASE);\n"
        "            if(dpuBlank) {\n"
        "                __atomic_store_n(&nativeLegacyPowerBlankDpu,0u,__ATOMIC_RELEASE);\n"
        "                (void)ops->blank(ops->context,false);\n"
        "                IOLog(\"sheng display: power key restores the panel (dpu)\\n\");\n"
        "                kickSwapQueue();\n"
        "                return;\n"
        "            }\n"
        "            if(nativeLegacyPowerBlankBackup && nativeLegacyPowerBlankBytes>=len) {\n"
        "                nativeLegacyPowerBlankCopy(reinterpret_cast<volatile uint8_t *>(bootMapping->getVirtualAddress()),nativeLegacyPowerBlankBackup,len);\n"
        "                __asm__ volatile(\"dsb sy\" ::: \"memory\");shadowValid=false;\n"
        "            }\n"
        "            IOLog(\"sheng display: power key restores the panel\\n\");\n"
        "            kickSwapQueue();\n"
        "        }\n"
        "    }\n"
        "    // Called by the GPU client's completion (any thread): the swap is finished on the framebuffer's work loop.\n",
    )
    # While blanked, complete swaps without copying so the saved frame stays the displayed one.
    assert s.count("        if(presentNotDue(request))return;\n") == 1
    sub(
        "        if(presentNotDue(request))return;\n",
        "        if(presentNotDue(request))return;\n"
        "        if(__atomic_load_n(&nativeLegacyPowerBlanked,__ATOMIC_ACQUIRE) && !__atomic_load_n(&nativeLegacyPowerBlankDpu,__ATOMIC_ACQUIRE)) {\n"
        "            noteScanTaken(request,&scanBlank);transferred=true;\n"
        "            native_legacy_transfer_observed(kIOReturnSuccess,request,0);\n"
        "            finishTransfer(request,false,mach_absolute_time());return;\n"
        "        }\n",
    )
    # An in-flight GPU copy after a blank must not paint over the black screen.
    sub(
        "        gpuRequest=nullptr;\n        if(gpuRetired) {\n",
        "        gpuRequest=nullptr;\n        if(__atomic_load_n(&nativeLegacyPowerBlanked,__ATOMIC_ACQUIRE) && !__atomic_load_n(&nativeLegacyPowerBlankDpu,__ATOMIC_ACQUIRE))fillPowerBlank();\n        if(gpuRetired) {\n",
    )
    # Export the toggle used by ButtonProbe (runs the change on the display work loop).
    sub(
        "extern \"C\" void native_legacy_gpu_complete(void *display,int status) {if(display)static_cast<NativeLegacyDisplay *>(display)->gpuComplete(status);}\n",
        "extern \"C\" void native_legacy_gpu_complete(void *display,int status) {if(display)static_cast<NativeLegacyDisplay *>(display)->gpuComplete(status);}\n"
        "extern \"C\" int native_legacy_power_blank_toggle(void) {\n"
        "    NativeLegacyDisplay *d=__atomic_load_n(&nativeLegacyPowerBlankDisplay,__ATOMIC_ACQUIRE);\n"
        "    if(!d)return 0;\n"
        "    IOWorkLoop *loop=d->getWorkLoop();\n"
        "    if(!loop)return 0;\n"
        "    const int target=!__atomic_load_n(&nativeLegacyPowerBlanked,__ATOMIC_ACQUIRE);\n"
        "    return loop->runAction([](OSObject *owner,void *,void *,void *,void *)->IOReturn {\n"
        "        if(auto *self=static_cast<NativeLegacyDisplay *>(owner))self->applyPowerBlank();\n"
        "        return kIOReturnSuccess;\n"
        "    },d)==kIOReturnSuccess?target:-1;\n"
        "}\n",
    )

p.write_text(s, encoding="utf-8")
print("power blank patch applied", p)
