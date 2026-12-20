"""Publish preferredUIScale on the timing element so macOS lays out larger HiDPI points on the native scanout.

QuartzCore's WindowServer IOMFBDisplay reads preferredUIScale from its timing/display attribute dictionaries
(windowserver-iomfb-display.cpp) and stores it on the CADisplayMode. NativeLegacyDisplay publishes
TimingElements as IOAVVideoTimingElement objects without that Apple-driver-only key, so WindowServer keeps
the unscaled points. Add preferredUIScale from offline-legacy-unit-scale to DisplayAttributes, and also
re-serialize the timing array through the IOKit XML codec to add it to each timing dictionary when the
elements serialize as dictionaries. The native scanout surface stays 1440x3200; only the point size
QuartzCore derives from it changes.

    python3 device/patches/preferred-ui-scale.py UniXNU/drivers/GopFramebuffer/NativeLegacyDisplay.cpp
"""
import sys
from pathlib import Path

ATTRIBUTES_ANCHOR = '        OSObject *timing=native_legacy_ioav_timing(timingData,2,4);'
ATTRIBUTES_REPLACEMENT = '''        unsigned uiScale=1;PE_parse_boot_argn("offline-legacy-unit-scale",&uiScale,sizeof(uiScale));
        if(uiScale<1 || uiScale>4)uiScale=1;
        OSObject *timing=native_legacy_ioav_timing(timingData,2,4);'''
ATTRIBUTE_KEY_OLD = '!putNumber(attributes,"ContinuousFrequencySupport",3) ||'
ATTRIBUTE_KEY_NEW = '!putNumber(attributes,"ContinuousFrequencySupport",3) || !putNumber(attributes,"preferredUIScale",uiScale) ||'

INCLUDE_ANCHOR = '#include <libkern/c++/OSNumber.h>'
INCLUDES = [
    '#include <libkern/c++/OSArray.h>',
    '#include <libkern/c++/OSSerialize.h>',
    '#include <libkern/c++/OSString.h>',
    '#include <libkern/c++/OSUnserialize.h>',
]

PROPERTY_OLD = '            done=setProperty("DisplayAttributes",attributes) && setProperty("Transport",transport) && setProperty("ColorElements",colors) &&\n                 setProperty("TimingElements",timings) && setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling);'

# The timing dictionary patch below only applies when IOAVVideoTimingElement serializes as an OSDictionary;
# also set preferredUIScale on DisplayAttributes (the IOMFB display attributes dictionary) so QuartzCore's
# IOMFBDisplay reads the requested point scale either way.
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
                 setProperty("TimingElements",publishedTimings?publishedTimings:(OSObject *)timings) && setProperty("IOMFBMaxSrcPixels",source) && setProperty("IOMFBScalingLimits",scaling);
            OSSafeReleaseNULL(publishedTimings);'''

EDID_ANCHOR = '        for(unsigned at=90;at<126;at+=18)edid[at+3]=0x10;   // dummy descriptors'
EDID_REPLACEMENT = '''        for(unsigned at=90;at<126;at+=18)edid[at+3]=0x10;   // dummy descriptors
        {   // 360x800 @120 Hz detailed timing: a phone-sized UI mode (360x800 points at 2x backing).
            const uint32_t sw=360,sh=800,hb=160,vb=23,hf=48,hs=32,vf=3,vs=6;
            const uint64_t sclock=(uint64_t)(sw+hb)*(sh+vb)*120/10000;
            uint8_t *sd=edid+90;
            sd[0]=(uint8_t)sclock;sd[1]=(uint8_t)(sclock>>8);
            sd[2]=(uint8_t)sw;sd[3]=(uint8_t)hb;sd[4]=(uint8_t)(((sw>>8)&0xf)<<4|((hb>>8)&0xf));
            sd[5]=(uint8_t)sh;sd[6]=(uint8_t)vb;sd[7]=(uint8_t)(((sh>>8)&0xf)<<4|((vb>>8)&0xf));
            sd[8]=(uint8_t)hf;sd[9]=(uint8_t)hs;sd[10]=(uint8_t)((vf&0xf)<<4|(vs&0xf));sd[11]=0;
            sd[12]=0;sd[13]=0;sd[14]=0;sd[15]=0;sd[16]=0;sd[17]=0x1a;
        }'''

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
    if s.count(ATTRIBUTE_KEY_OLD) != 1:
        raise SystemExit(f'{path}: attributes key anchor count {s.count(ATTRIBUTE_KEY_OLD)}')
    s = s.replace(ATTRIBUTE_KEY_OLD, ATTRIBUTE_KEY_NEW, 1)
    if s.count(PROPERTY_OLD) != 1:
        raise SystemExit(f'{path}: publishDisplayAttributes anchor count {s.count(PROPERTY_OLD)}')
    s = s.replace(PROPERTY_OLD, PROPERTY_NEW, 1)
    if s.count(EDID_ANCHOR) != 1:
        raise SystemExit(f'{path}: EDID anchor count {s.count(EDID_ANCHOR)}')
    s = s.replace(EDID_ANCHOR, EDID_REPLACEMENT, 1)
    path.write_text(s, encoding='utf-8')
    print(f'{path}: preferredUIScale timing patch applied')

if __name__ == '__main__':
    for arg in sys.argv[1:]:
        patch(Path(arg))
