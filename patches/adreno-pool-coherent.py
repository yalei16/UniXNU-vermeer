"""Let the GPU's outside-window memory pool serve macOS's IO-coherent (default-attribute) owned BOs.

macOS's built-in arguments set gpu-owned-coherent=1, so every owned BO is cacheable and mapped
write-back inner-shareable for the GPU. NativeAdrenoPoolAllocate refused every BO that was not
write-combined (fallback kind), so gpu-pool=1 served zero BOs. A coherent BO already skips the
kernel's post-zero-fill clean; the pool's temporary write-combined mapping can zero-fill it and the
existing viewed-page cache pass drops a cacheable client view's lines before reuse. Carry the
coherent flag through prepareSystem/allocateSystem, accept those BOs, and map their client views
with the default cacheable mode instead of kIOWriteCombineCache.

    python3 device/patches/adreno-pool-coherent.py \
        UniXNU/drivers/Adreno740/NativeAdrenoPool.h \
        UniXNU/drivers/Adreno740/NativeAdrenoPool.cpp \
        UniXNU/drivers/Adreno740/NativeAdrenoMemory.cpp \
        UniXNU/drivers/Adreno740/NativeAdrenoPublish.cpp
"""
import sys
from pathlib import Path

edits = {
    'NativeAdrenoPool.h': [
        (
            ' * [6] kind (a BO that is not write-combined needs cacheable pages), [7] the zero fill or the cache pass before it failed.',
            ' * [6] kind (a default-attribute BO that is not IO-coherent needs a kernel cacheable clean the pool cannot do), [7] the zero fill or the\n'
            ' * cache pass before it failed.',
        ),
        (
            ' * kIOReturnUnsupported when the pool is not for this BO (no range, gpu-pool=0, not write-combined), kIOReturnNoResources when it\n'
            ' * cannot serve it now, kIOReturnNoMemory without kernel memory for the grant, kIOReturnIOError when the pages could not be made\n'
            ' * clean (they go back to the pool as they were). */\n'
            'IOReturn NativeAdrenoPoolAllocate(size_t bytes,uint64_t limit,bool write_combined,NativeAdrenoPoolGrant **out);',
            ' * kIOReturnUnsupported when the pool is not for this BO (no range, gpu-pool=0, default-attribute without IO-coherent owned BOs),\n'
            ' * kIOReturnNoResources when it cannot serve it now, kIOReturnNoMemory without kernel memory for the grant, kIOReturnIOError when\n'
            ' * the pages could not be made clean (they go back to the pool as they were). A coherent BO skips the kernel\'s post-zero-fill clean\n'
            ' * (the GPU reads owned BOs coherently through SMMU WB-IS PTEs), so its pages may come from the pool too; its client views are\n'
            ' * cacheable and the viewed-page cache pass drops their lines before the pages change hands. */\n'
            'IOReturn NativeAdrenoPoolAllocate(size_t bytes,uint64_t limit,bool write_combined,bool coherent,NativeAdrenoPoolGrant **out);',
        ),
    ],
    'NativeAdrenoPool.cpp': [
        (
            'IOReturn NativeAdrenoPoolAllocate(size_t bytes,uint64_t limit,bool write_combined,NativeAdrenoPoolGrant **out)\n'
            '{\n'
            '    if(!out)return kIOReturnBadArgument;\n'
            '    *out=nullptr;\n'
            '    if(!bytes || (bytes&4095))return kIOReturnBadArgument;\n'
            '    if(!NativeAdrenoPoolUsable()) {noteFallback(NativeAdrenoPoolNoRange);return kIOReturnUnsupported;}\n'
            '    /* A BO with the default attribute is cleaned through the kernel\'s cacheable physical aperture, which has no pool page. */\n'
            '    if(!write_combined) {noteFallback(NativeAdrenoPoolKind);return kIOReturnUnsupported;}',
            'IOReturn NativeAdrenoPoolAllocate(size_t bytes,uint64_t limit,bool write_combined,bool coherent,NativeAdrenoPoolGrant **out)\n'
            '{\n'
            '    if(!out)return kIOReturnBadArgument;\n'
            '    *out=nullptr;\n'
            '    if(!bytes || (bytes&4095))return kIOReturnBadArgument;\n'
            '    if(!NativeAdrenoPoolUsable()) {noteFallback(NativeAdrenoPoolNoRange);return kIOReturnUnsupported;}\n'
            '    /* A default-attribute non-coherent BO is cleaned through the kernel\'s cacheable physical aperture, which has no pool page.\n'
            '     * A coherent BO skips that clean (the GPU maps owned BOs WB-IS) and only needs the zero fill through a WC mapping here. */\n'
            '    if(!write_combined && !coherent) {noteFallback(NativeAdrenoPoolKind);return kIOReturnUnsupported;}',
        ),
    ],
    'NativeAdrenoMemory.cpp': [
        (
            'if(NativeAdrenoPoolAllocate(bytes,UINT64_C(1)<<bits,write_combined,&grant)==kIOReturnSuccess) {',
            'if(NativeAdrenoPoolAllocate(bytes,UINT64_C(1)<<bits,write_combined,coherent,&grant)==kIOReturnSuccess) {',
        ),
        (
            '} else if(prepared || NativeAdrenoPoolAllocate(bytes,UINT64_C(1)<<bits,write_combined,&grant_)!=kIOReturnSuccess) {',
            '} else if(prepared || NativeAdrenoPoolAllocate(bytes,UINT64_C(1)<<bits,write_combined,coherent,&grant_)!=kIOReturnSuccess) {',
        ),
    ],
    'NativeAdrenoPublish.cpp': [
        (
            ' * its own descriptor, and a pool BO\'s view its physical runs, write-combined (NativeAdrenoPoolView).',
            ' * its own descriptor, and a pool BO\'s view its physical runs in the BO\'s cache mode (NativeAdrenoPoolView).',
        ),
        (
            'class NativeAdrenoPoolView : public IOGeneralMemoryDescriptor {\n'
            '    OSDeclareDefaultStructors(NativeAdrenoPoolView)\n'
            '    NativeAdrenoPoolGrant *grant_=nullptr;\n'
            '    bool tracked_=false;   /* the kernel drops the grant\'s reference at the pager\'s close (NativeAdrenoPoolViewClosed), not free() */\n'
            'public:\n'
            '    static NativeAdrenoPoolView *make(NativeAdrenoPoolGrant *grant);\n'
            '    void free() APPLE_KEXT_OVERRIDE;\n'
            '};\n'
            'OSDefineMetaClassAndStructors(NativeAdrenoPoolView,IOGeneralMemoryDescriptor)\n'
            'NativeAdrenoPoolView *NativeAdrenoPoolView::make(NativeAdrenoPoolGrant *grant)\n'
            '{\n'
            '    if(!grant || !grant->count)return nullptr;\n'
            '    IOAddressRange *ranges=IONewData(IOAddressRange,grant->count);\n'
            '    if(!ranges)return nullptr;\n'
            '    for(uint32_t i=0;i<grant->count;++i)ranges[i]={grant->runs[i].physical,grant->runs[i].bytes};\n'
            '    NativeAdrenoPoolView *view=new NativeAdrenoPoolView;\n'
            '    /* The descriptor copies the ranges. Its own cache mode is what a mapping that names none gets. */\n'
            '    if(view && !view->initWithOptions(ranges,grant->count,0,nullptr,static_cast<IOOptionBits>(kIODirectionInOut)|\n'
            '        static_cast<IOOptionBits>(kIOMemoryTypePhysical64)|(static_cast<IOOptionBits>(kIOWriteCombineCache)<<kIOMemoryBufferCacheShift),nullptr)) {\n'
            '        view->release();view=nullptr;\n'
            '    }\n'
            '    IODeleteData(ranges,IOAddressRange,grant->count);\n'
            '    if(view) {',
            'class NativeAdrenoPoolView : public IOGeneralMemoryDescriptor {\n'
            '    OSDeclareDefaultStructors(NativeAdrenoPoolView)\n'
            '    NativeAdrenoPoolGrant *grant_=nullptr;\n'
            '    bool tracked_=false;   /* the kernel drops the grant\'s reference at the pager\'s close (NativeAdrenoPoolViewClosed), not free() */\n'
            '    bool write_combined_=true;\n'
            'public:\n'
            '    static NativeAdrenoPoolView *make(NativeAdrenoPoolGrant *grant,bool write_combined);\n'
            '    bool writeCombined() const {return write_combined_;}\n'
            '    void free() APPLE_KEXT_OVERRIDE;\n'
            '};\n'
            'OSDefineMetaClassAndStructors(NativeAdrenoPoolView,IOGeneralMemoryDescriptor)\n'
            'NativeAdrenoPoolView *NativeAdrenoPoolView::make(NativeAdrenoPoolGrant *grant,bool write_combined)\n'
            '{\n'
            '    if(!grant || !grant->count)return nullptr;\n'
            '    IOAddressRange *ranges=IONewData(IOAddressRange,grant->count);\n'
            '    if(!ranges)return nullptr;\n'
            '    for(uint32_t i=0;i<grant->count;++i)ranges[i]={grant->runs[i].physical,grant->runs[i].bytes};\n'
            '    NativeAdrenoPoolView *view=new NativeAdrenoPoolView;\n'
            '    /* The descriptor copies the ranges. Its own cache mode is what a mapping that names none gets: write-combined for a BO the GPU\n'
            '     * reads non-cacheably, default cacheable for a coherent BO whose GPU PTEs are write-back inner-shareable. */\n'
            '    const IOOptionBits cache=(write_combined?static_cast<IOOptionBits>(kIOWriteCombineCache):0)<<kIOMemoryBufferCacheShift;\n'
            '    if(view && !view->initWithOptions(ranges,grant->count,0,nullptr,static_cast<IOOptionBits>(kIODirectionInOut)|\n'
            '        static_cast<IOOptionBits>(kIOMemoryTypePhysical64)|cache,nullptr)) {\n'
            '        view->release();view=nullptr;\n'
            '    }\n'
            '    IODeleteData(ranges,IOAddressRange,grant->count);\n'
            '    if(view) {\n'
            '        view->write_combined_=write_combined;',
        ),
        (
            '        v->descriptor->retain();*memory=v->descriptor;\n'
            '        *options=kIOMapAnywhere|(OSDynamicCast(NativeAdrenoPoolView,v->descriptor)?kIOMapWriteCombineCache:kIOMapInhibitCache);',
            '        v->descriptor->retain();*memory=v->descriptor;\n'
            '        NativeAdrenoPoolView *pool=OSDynamicCast(NativeAdrenoPoolView,v->descriptor);\n'
            '        *options=kIOMapAnywhere|(pool?(pool->writeCombined()?kIOMapWriteCombineCache:0):kIOMapInhibitCache);',
        ),
        (
            '    else if(backing && backing->poolGrant()) {\n'
            '        /* Pool pages: the view describes the grant\'s physical runs, write-combined as the client\'s view of any system BO is (the\n'
            '         * GPU maps them non-cacheable), and holds the grant until IOKit frees it (NativeAdrenoPoolView). */\n'
            '        NativeAdrenoPoolView *descriptor=v && !v->descriptor?NativeAdrenoPoolView::make(backing->poolGrant()):nullptr;\n'
            '        if(!descriptor)status=v && !v->descriptor?kIOReturnNoMemory:kIOReturnNoResources;\n'
            '        else {\n'
            '            v->token=type;v->descriptor=descriptor;v->bytes=backing->bytes();   /* the cache keeps make()\'s reference */\n'
            '            NativeAdrenoNoteHolder(native_adreno_view_owners,pid_,int64_t(v->bytes));\n'
            '            descriptor->retain();*memory=descriptor;\n'
            '            *options=kIOMapAnywhere|kIOMapWriteCombineCache;',
            '    else if(backing && backing->poolGrant()) {\n'
            '        /* Pool pages: the view describes the grant\'s physical runs in the BO\'s own cache mode (write-combined for a non-coherent\n'
            '         * BO the GPU maps non-cacheable, default cacheable for a coherent BO with write-back inner-shareable PTEs), and holds\n'
            '         * the grant until IOKit frees it (NativeAdrenoPoolView). */\n'
            '        const bool write_combined=backing->writeCombined();\n'
            '        NativeAdrenoPoolView *descriptor=v && !v->descriptor?NativeAdrenoPoolView::make(backing->poolGrant(),write_combined):nullptr;\n'
            '        if(!descriptor)status=v && !v->descriptor?kIOReturnNoMemory:kIOReturnNoResources;\n'
            '        else {\n'
            '            v->token=type;v->descriptor=descriptor;v->bytes=backing->bytes();   /* the cache keeps make()\'s reference */\n'
            '            NativeAdrenoNoteHolder(native_adreno_view_owners,pid_,int64_t(v->bytes));\n'
            '            descriptor->retain();*memory=descriptor;\n'
            '            *options=kIOMapAnywhere|(write_combined?kIOMapWriteCombineCache:0);',
        ),
    ],
}

for arg in sys.argv[1:]:
    path = Path(arg)
    s = path.read_text(encoding='utf-8')
    pairs = edits.get(path.name)
    if not pairs:
        raise SystemExit(f'{arg}: no edit table for this file')
    for old, new in pairs:
        if s.count(old) != 1:
            raise SystemExit(f'{arg}: anchor count {s.count(old)}: {old[:80]!r}')
        s = s.replace(old, new, 1)
    path.write_text(s, encoding='utf-8')
    print(f'{arg}: {len(pairs)} pool coherent edit(s) applied')
