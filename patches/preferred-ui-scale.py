"""Publish preferredUIScale on the timing element so macOS lays out larger HiDPI points on the native scanout.

QuartzCore's WindowServer IOMFBDisplay reads preferredUIScale from its timing/display attribute dictionaries
(windowserver-iomfb-display.cpp) and stores it on the CADisplayMode. NativeLegacyDisplay publishes
TimingElements/PreferredTimingElements as IOAVVideoTimingElement objects without that Apple-driver-only key, so WindowServer keeps
the unscaled points. Add preferredUIScale from offline-legacy-unit-scale to DisplayAttributes, and also
re-serialize the timing array through the IOKit XML codec to add it to each timing dictionary when the
elements serialize as dictionaries. The native scanout surface stays 1440x3200; only the point size
QuartzCore derives from it changes.

Anchors target the newer GopFramebuffer (c24022f) publishDisplayAttributes/publishDisplayContainer.

    python3 device/patches/preferred-ui-scale.py UniXNU/drivers/GopFramebuffer/NativeLegacyDisplay.cpp
"""
import sys
from pathlib import Path

ATTRIBUTES_ANCHOR = '        OSObject *timing=native_legacy_ioav_timing(timingData,2,4);'
ATTRIBUTES_REPLACEMENT = '''        unsigned uiScale=1;PE_parse_boot_argn("offline-legacy-unit-scale",&uiScale,sizeof(uiScale));
        if(uiScale<1 || uiScale>4)uiScale=1;
        // Publish the timing at 1/timingDiv of the scanout (blanking included, pixel clock recomputed): with
        // timing-div=4 and unit-scale=4 a 1440x3200 panel offers 360x800 points with 4x backing (1440x3200,
        // native scanout, no scaling). With timing-div=2 and unit-scale=2 it offers 720x1600 points at 2x.
        // NativeFormatHorizontal/VerticalPixels must shrink with it: WindowServer derives the mode list from
        // those attributes; preferredUIScale then selects the HiDPI backing scale.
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

PROPERTY_OLD = '''            done=setProperty("DisplayAttributes",attributes) && setProperty("Transport",transport) && setProperty("ColorElements",colors) &&
                 setProperty("TimingElements",timings) && setProperty("PreferredTimingElements",timings) &&
                 setDigitalOutMode(kDisplayColorID,kDisplayTimingID)==kIOReturnSuccess &&
                 setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling);'''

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
                 setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling);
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


# Advertise display rotation capability so WindowServer can offer landscape (800x360) modes.
ROTATION_ANCHOR = '                if(valid)native_legacy_hotplug_notify(this,1);'
ROTATION_REPLACEMENT = '''                if(valid)setProperty("IOMFBSupportsRotation",kOSBooleanTrue);
                if(valid)native_legacy_hotplug_notify(this,1);'''

def patch(path):
    s = path.read_text(encoding='utf-8')
    if 'preferredUIScale' in s:
        raise SystemExit(f'{path}: preferredUIScale already patched')
    if INCLUDE_ANCHOR not in s:
        raise SystemExit(f'{path}: include anchor missing')
    s = s.replace(INCLUDE_ANCHOR, INCLUDE_ANCHOR + '\n' + '\n'.join(INCLUDES), 1)
    if s.count(ATTRIBUTES_ANCHOR) != 1:
        raise SystemExit(f'{path}: timing anchor count {s.count(ATTRIBUTES_ANCHOR)}')
    s = s.replace(ATTRIBUTES_ANCHOR, ATTRIBUTES_REPLACEMENT, 1)
    if s.count(NATIVE_FORMAT_OLD) != 1:
        raise SystemExit(f'{path}: native format anchor count {s.count(NATIVE_FORMAT_OLD)}')
    s = s.replace(NATIVE_FORMAT_OLD, NATIVE_FORMAT_NEW, 1)
    if s.count(ATTRIBUTE_KEY_OLD) != 1:
        raise SystemExit(f'{path}: attributes key anchor count {s.count(ATTRIBUTE_KEY_OLD)}')
    s = s.replace(ATTRIBUTE_KEY_OLD, ATTRIBUTE_KEY_NEW, 1)
    if s.count(PROPERTY_OLD) != 1:
        raise SystemExit(f'{path}: publishDisplayAttributes anchor count {s.count(PROPERTY_OLD)}')
    s = s.replace(PROPERTY_OLD, PROPERTY_NEW, 1)
    if s.count(EDID_ANCHOR) != 1:
        raise SystemExit(f'{path}: EDID DTD anchor count {s.count(EDID_ANCHOR)}')
    s = s.replace(EDID_ANCHOR, EDID_REPLACEMENT, 1)
    if s.count(ROTATION_ANCHOR) != 1:
        raise SystemExit(f'{path}: rotation anchor count {s.count(ROTATION_ANCHOR)}')
    s = s.replace(ROTATION_ANCHOR, ROTATION_REPLACEMENT, 1)
    path.write_text(s, encoding='utf-8')
    print(f'{path}: preferredUIScale timing patch applied')

if __name__ == '__main__':
    for arg in sys.argv[1:]:
        patch(Path(arg))
