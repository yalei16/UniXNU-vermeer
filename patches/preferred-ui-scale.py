"""Publish preferredUIScale and truthful macOS display capabilities for K70 HiDPI scaling.

Publishes preferredUIScale/timing from offline-legacy-unit-scale and timing-div (720x1600 points @2x on
the 1440x3200 panel), and adds the OPD2515-proven R0 capabilities used by macOS 27.3 scaled HiDPI modes:

  - ProductAttributes.ManufacturerID=BOE + 64-bit little-endian ASCII ProductID "A19255" (0x353532393141)
    so SkyLight/CoreDisplay matches the Display Override plist at
    /Library/Displays/Contents/Resources/Overrides/DisplayVendorID-610/DisplayProductID-19255;
  - RGBLayer_MinScaleFraction=1 / RGBLayer_MaxScale=2, YUV 1/1, so the 720x1600 backing mode
    (360x800 points @2x) passes SkyLight/SanitizeDimensionScale as a 2x scale to the 1440x3200 panel;
  - FullFrameRequired=1, IOMFBSupportsRotation=false, SupportsRotation=false, IOMFBDisableFlip=true,
    so WindowServer does rotation/scaling in QuartzCore's GPU assembly surface and submits native
    1440x3200 full-frame swaps to the DPU direct-scanout path. Pair with dyld_shared_cache text_fixup
    +0x5de5d24 (IOMFBDisplay::use_assembly_surface) in board.toml.

Anchors target the newer GopFramebuffer (c24022f) publishDisplayAttributes/publishDisplayContainer.

    python3 device/patches/preferred-ui-scale.py UniXNU/drivers/GopFramebuffer/NativeLegacyDisplay.cpp
"""
import sys
from pathlib import Path

ATTRIBUTES_ANCHOR = '        OSObject *timing=native_legacy_ioav_timing(timingData,2,4);'
ATTRIBUTES_REPLACEMENT = '''        unsigned uiScale=1;PE_parse_boot_argn("offline-legacy-unit-scale",&uiScale,sizeof(uiScale));
        if(uiScale<1 || uiScale>4)uiScale=1;
        // Publish the timing at 1/timingDiv of the scanout (blanking included, pixel clock recomputed): with
        // timing-div=2 and unit-scale=2 a 1440x3200 panel offers 720x1600 points at 2x. The Display Override
        // adds a 720x1600 backing (360x800 points @2x) scaled mode for GPU assembly -> native direct scanout.
        unsigned timingDiv=1;PE_parse_boot_argn("offline-legacy-timing-div",&timingDiv,sizeof(timingDiv));
        if(timingDiv<1 || timingDiv>4)timingDiv=1;
        if(timingDiv>1) {
            static const unsigned offsets[]={4,8,12,16,20,36,40,44,48,52};
            for(unsigned i=0;i<sizeof(offsets)/sizeof(offsets[0]);++i) {
                uint32_t v=0;memcpy(&v,timingData+offsets[i],4);v/=timingDiv;memcpy(timingData+offsets[i],&v,4);
            }
            uint32_t ht=0,vt=0;memcpy(&ht,timingData+4,4);memcpy(&vt,timingData+36,4);
            uint32_t clock=(uint32_t)((uint64_t)ht*vt*(hz?hz:60));memcpy(timingData+68,&clock,4);
        }
        OSObject *timing=native_legacy_ioav_timing(timingData,2,4);'''
NATIVE_FORMAT_OLD = '!putNumber(attributes,"NativeFormatHorizontalPixels",width) || !putNumber(attributes,"NativeFormatVerticalPixels",height) ||'
NATIVE_FORMAT_NEW = '!putNumber(attributes,"NativeFormatHorizontalPixels",width/timingDiv) || !putNumber(attributes,"NativeFormatVerticalPixels",height/timingDiv) ||'
ATTRIBUTE_KEY_OLD = '!putNumber(attributes,"ContinuousFrequencySupport",3) ||'
ATTRIBUTE_KEY_NEW = '!putNumber(attributes,"ContinuousFrequencySupport",3) || !putNumber(attributes,"preferredUIScale",uiScale) ||'

INCLUDE_ANCHOR = '#include <libkern/c++/OSString.h>'
INCLUDES = [
    '#include <libkern/c++/OSArray.h>',
    '#include <libkern/c++/OSSerialize.h>',
    '#include <libkern/c++/OSUnserialize.h>',
]

PRODUCT_OLD = '!putString(product,"ManufacturerID","UNX") || !putNumber(product,"ProductID",0) || !putNumber(product,"SerialNumber",0) ||'
PRODUCT_NEW = '!putString(product,"ManufacturerID","BOE") || !putNumber(product,"ProductID",0x353532393141ULL,64) || !putNumber(product,"SerialNumber",0) ||'

SCALING_DECL_OLD = '*source=OSDictionary::withCapacity(5),*scaling=OSDictionary::withCapacity(2);'
SCALING_DECL_NEW = '*source=OSDictionary::withCapacity(5),*scaling=OSDictionary::withCapacity(4);'
SCALING_OLD = 'if(!putNumber(scaling,"RGBLayer_MinScaleFraction",4) || !putNumber(scaling,"RGBLayer_MaxScale",4))break;'
SCALING_NEW = ('if(!putNumber(scaling,"RGBLayer_MinScaleFraction",1) || !putNumber(scaling,"RGBLayer_MaxScale",2) ||\n'
               '               !putNumber(scaling,"YUVLayer_MinScaleFraction",1) || !putNumber(scaling,"YUVLayer_MaxScale",1))break;')

LAYER_OLD = (
    '    void publishOneLayer() {\n'
    '        OSDictionary *layers=OSDictionary::withCapacity(1);\n'
    '        OSNumber *count=OSNumber::withNumber(1ULL,32);\n'
    '        if(layers && count && layers->setObject("MaxNumLayers",count))setProperty("IOMFBNumLayers",layers);\n'
    '        OSSafeReleaseNULL(count);OSSafeReleaseNULL(layers);'
)
LAYER_NEW = (
    '    void publishOneLayer() {\n'
    '        OSDictionary *layers=OSDictionary::withCapacity(2);\n'
    '        OSNumber *count=OSNumber::withNumber(1ULL,32);\n'
    '        OSNumber *full=OSNumber::withNumber(1ULL,32);\n'
    '        if(layers && count && full && layers->setObject("MaxNumLayers",count) && layers->setObject("FullFrameRequired",full))setProperty("IOMFBNumLayers",layers);\n'
    '        OSSafeReleaseNULL(full);OSSafeReleaseNULL(count);OSSafeReleaseNULL(layers);\n'
    '        setProperty("IOMFBDisableFlip",kOSBooleanTrue);'
)

PROPERTY_OLD = '''            done=setProperty("DisplayAttributes",attributes) && setProperty("Transport",transport) && setProperty("ColorElements",colors) &&
                 setProperty("TimingElements",timings) && setProperty("PreferredTimingElements",timings) &&
                 setDigitalOutMode(kDisplayColorID,kDisplayTimingID)==kIOReturnSuccess &&
                 setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling);'''
PROPERTY_V2_OLD = '''            done=setProperty("DisplayAttributes",attributes) && setProperty("Transport",transport) && setProperty("ColorElements",colors) &&
                 setProperty("TimingElements",timings) && setProperty("PreferredTimingElements",timings) &&
                 setDigitalOutMode(kDisplayColorID,kDisplayTimingID)==kIOReturnSuccess &&
                 setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling) &&
                 setProperty("IOMFBSupportsRotation",kOSBooleanFalse) && setProperty("SupportsRotation",kOSBooleanFalse) &&
                 setProperty("IOMFBDisableFlip",kOSBooleanTrue);'''

# Set preferredUIScale on DisplayAttributes (the IOMFB display attributes dictionary) and, when the timing
# elements serialize as dictionaries, on each timing dictionary through the IOKit XML codec.
PROPERTY_NEW = '''            OSObject *publishedTimings=nullptr;
            if(uiScale>1 && timings) {
                OSSerialize *xml=OSSerialize::withCapacity(16384);
                if(xml && timings->serialize(xml)) {
                    OSString *parseError=nullptr;
                    OSObject *parsed=OSUnserializeXML(xml->text(),xml->getLength(),&parseError);
                    OSSafeReleaseNULL(parseError);
                    OSArray *tree=OSDynamicCast(OSArray,parsed);
                    if(tree && tree->getCount()) {
                        bool scaled=true;
                        for(unsigned i=0;i<tree->getCount();++i) {
                            OSDictionary *entry=OSDynamicCast(OSDictionary,tree->getObject(i));
                            OSNumber *number=entry?OSNumber::withNumber((uint64_t)uiScale,32):nullptr;
                            if(!entry || !number || !entry->setObject("preferredUIScale",number))scaled=false;
                            OSSafeReleaseNULL(number);
                            if(!scaled)break;
                        }
                        if(scaled)publishedTimings=parsed;
                    }
                    if(!publishedTimings)OSSafeReleaseNULL(parsed);
                }
                OSSafeReleaseNULL(xml);
            }
            IOLog("NativeLegacyDisplay: preferredUIScale=%u published=%d\\n",uiScale,publishedTimings?1:0);
            done=setProperty("DisplayAttributes",attributes) && setProperty("Transport",transport) && setProperty("ColorElements",colors) &&
                 setProperty("TimingElements",publishedTimings?publishedTimings:(OSObject *)timings) &&
                 setProperty("PreferredTimingElements",publishedTimings?publishedTimings:(OSObject *)timings) &&
                 setDigitalOutMode(kDisplayColorID,kDisplayTimingID)==kIOReturnSuccess &&
                 setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling) &&
                 setProperty("IOMFBSupportsRotation",kOSBooleanFalse) && setProperty("SupportsRotation",kOSBooleanFalse) &&
                 setProperty("IOMFBDisableFlip",kOSBooleanTrue);
            OSSafeReleaseNULL(publishedTimings);'''

# The attached IODisplay's EDID is what CoreDisplay reads for the mode list: its base detailed timing
# stays 1440x3200 while only TimingElements/DisplayAttributes shrink, and CGDisplayCopyAllDisplayModes
# kept the 1440x3200 mode family. Publish the same scaled DTD in the EDID (image size stays physical).
EDID_ANCHOR = '''        uint8_t *d=edid+54;
        d[0]=(uint8_t)clock;d[1]=(uint8_t)(clock>>8);
        d[2]=(uint8_t)width;d[3]=(uint8_t)hBlank;d[4]=(uint8_t)(((width>>8)&0xf)<<4|((hBlank>>8)&0xf));
        d[5]=(uint8_t)height;d[6]=(uint8_t)vBlank;d[7]=(uint8_t)(((height>>8)&0xf)<<4|((vBlank>>8)&0xf));
        d[8]=(uint8_t)hFront;d[9]=(uint8_t)hSync;d[10]=(uint8_t)((vFront&0xf)<<4|(vSync&0xf));d[11]=0;
'''
EDID_REPLACEMENT = '''        unsigned edidDiv=1;PE_parse_boot_argn("offline-legacy-timing-div",&edidDiv,sizeof(edidDiv));
        if(edidDiv<1 || edidDiv>4)edidDiv=1;
        const uint32_t ew=width/edidDiv,eh=height/edidDiv,ehBlank=hBlank/edidDiv,evBlank=vBlank/edidDiv,
                 ehFront=hFront/edidDiv,ehSync=hSync/edidDiv,evFront=vFront/edidDiv,evSync=vSync/edidDiv;
        uint32_t eclock=(uint32_t)((uint64_t)(ew+ehBlank)*(eh+evBlank)*hz/10000);if(eclock>0xffff)eclock=0xffff;
        uint8_t *d=edid+54;
        d[0]=(uint8_t)eclock;d[1]=(uint8_t)(eclock>>8);
        d[2]=(uint8_t)ew;d[3]=(uint8_t)ehBlank;d[4]=(uint8_t)(((ew>>8)&0xf)<<4|((ehBlank>>8)&0xf));
        d[5]=(uint8_t)eh;d[6]=(uint8_t)evBlank;d[7]=(uint8_t)(((eh>>8)&0xf)<<4|((evBlank>>8)&0xf));
        d[8]=(uint8_t)ehFront;d[9]=(uint8_t)ehSync;d[10]=(uint8_t)((evFront&0xf)<<4|(evSync&0xf));d[11]=0;
'''


def replace_once(s, old, new, label):
    count = s.count(old)
    if count != 1:
        raise SystemExit(f'{label}: anchor count {count}')
    return s.replace(old, new, 1)


def patch(path):
    s = path.read_text(encoding='utf-8')
    if 'preferredUIScale' in s:
        raise SystemExit(f'{path}: preferredUIScale already patched')
    s = replace_once(s, INCLUDE_ANCHOR, INCLUDE_ANCHOR + '\n' + '\n'.join(INCLUDES), 'include')
    s = replace_once(s, ATTRIBUTES_ANCHOR, ATTRIBUTES_REPLACEMENT, 'timing')
    s = replace_once(s, NATIVE_FORMAT_OLD, NATIVE_FORMAT_NEW, 'native format')
    s = replace_once(s, ATTRIBUTE_KEY_OLD, ATTRIBUTE_KEY_NEW, 'preferredUIScale key')
    s = replace_once(s, PRODUCT_OLD, PRODUCT_NEW, 'product id')
    s = replace_once(s, SCALING_DECL_OLD, SCALING_DECL_NEW, 'scaling capacity')
    s = replace_once(s, SCALING_OLD, SCALING_NEW, 'scaling limits')
    if LAYER_OLD in s:
        s = replace_once(s, LAYER_OLD, LAYER_NEW, 'publishOneLayer')
    elif 'setObject("FullFrameRequired",full)' not in s:
        raise SystemExit('publishOneLayer: anchor count 0')
    if PROPERTY_OLD in s:
        s = replace_once(s, PROPERTY_OLD, PROPERTY_NEW, 'display attributes')
    else:
        s = replace_once(s, PROPERTY_V2_OLD, PROPERTY_NEW, 'display attributes')
    s = replace_once(s, EDID_ANCHOR, EDID_REPLACEMENT, 'edid dtd')
    # Truthful zero-hardware-rotation capabilities: never remove IOMFBDisableFlip on the single-layer path.
    s = s.replace('removeProperty("IOMFBDisableFlip")', '')
    path.write_text(s, encoding='utf-8')
    print(f'{path}: preferredUIScale + display override capabilities applied')


if __name__ == '__main__':
    for arg in sys.argv[1:]:
        patch(Path(arg))
