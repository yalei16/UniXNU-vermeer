# Redmi K70 (vermeer) hardware facts used by this port

All values below were read out of the phone's own firmware, not guessed.
Sources: `vermeer.dtb` pulled from a booted K70 (`/sys/firmware/fdt`, 808716
bytes, sha256 `b983bc0d…`), `dtbo.img` split with `split_dtbo.py` (57
overlays), and the `vendor` logical partition extracted from the factory
`super.img`.

## Panel

| Item | Value |
| --- | --- |
| Panel node | `qcom,mdss_dsi_n11_42_02_0a_dsc_cmd` |
| Type | `dsi_cmd_mode` (command mode, **not** video mode) |
| Resolution | 1440 × 3200, 32 bpp |
| Brightness | 0…0xfff (4095), min 0x19 |
| Overlay | `overlay-53` / `overlay-54` (`n11_42`), base also in `overlay-32` |
| Reset sequence | `1 11 0` / `1 1 11` |
| esd irq | gpio 0x31 (49) |

Command-mode consequence: the ABL display controller must keep refreshing
the splash buffer after handoff. UniXNU's `GopFramebuffer` + legacy display
works only while that controller stays alive, so **do not enable the vendor
DisplayDxe chain** (`VERMEER_VENDOR_HW = 0` in `uefi-vermeer`).

## Touch — Goodix GT9916 (Berlin)

The Linux device tree this phone runs (`sm8550-xiaomi-vermeer.dts`) puts the
controller on **SPI4**, not I²C:

| Item | Value |
| --- | --- |
| compatible | `goodix,gt9916` |
| Bus | **SPI4**, chip select 0, 15 MHz |
| IRQ | GPIO 25 (0x19), `IRQ_TYPE_LEVEL_LOW` |
| Reset | GPIO 24 (0x18), active low |
| Max (driver units) | x 1080, y 2400 |
| Supplies | `avdd` = `vreg_l2b_3p0` |

The DTBO also carries an I²C `goodix-berlin@5d` node and a
`xiaomi,vermeer-spi` node; the I²C one is an alternate/QTS path, not the
active one on this unit. sheng's `ShengNovatekTouch` (NT36532E) does not
apply; the UniXNU path should use `QcomGeniSpi` (already a component) plus a
GT9916 Berlin protocol driver.


## Audio

| Item | Value |
| --- | --- |
| Codec | `qcom,wcd9385-codec` (split codec, tx/rx SWR slaves) |
| Speaker amps | **AW88261** smart PA at I²C `0x34` and `0x35` |
| Amp firmware | `qcom/aw88261_acf.bin` |
| Amp reset | GPIO 0xb6 (182) |
| Amp IRQ | GPIO 0x62 (98), flags 2 |
| Speaker switch | GPIO 0x44 (68) |
| Sound card | `sound` node with `asoc-codec` list |

sheng's `ShengCs35l43` / CS35L43 path does **not** apply. AudioReach (ADSP
+ GPR + GLINK) is common; the board HAL/amp route must be rewritten for
AW88261 + WCD9385.

## GPU / GMU

Register windows (stock DT, also encoded in `dts/vermeer.dts`):

| Window | Base | Size |
| --- | --- | --- |
| `kgsl_3d0_reg_memory` | 0x3d00000 | 0x40000 |
| `cx_misc` / `cx_mem` | 0x3d9e000 | 0x1000 |
| `cx_dbgc` | 0x3d61000 | 0x800 |
| `gmu` | 0x3d68000 | 0x37000 |
| `rscc` (vendor `gmu_ao_blk_dec0`) | 0x3d40000 | 0x10000 |
| `gmu_pdc` | 0xb280000 | 0x10000 |
| GPU SMMU | 0x3da0000 | 0x40000 |

Vendor GPU power levels (`qcom,gpu-pwrlevels-0`):

| # | freq Hz | ARC level | DDR vote index | acd-level |
| --- | --- | --- | --- | --- |
| 0 | 719000000 | 224 | 9 | 0x882e5ffd |
| 1 | 680000000 | 192 | 7 | 0x882e5ffd |
| 2 | 615000000 | 144 | 6 | 0xa82f5ffd |
| 3 | 550000000 | 128 | 3 | 0xe0285ffd |
| 4 | 475000000 | 80 | 3 | 0xe0285ffd |
| 5 | 401000000 | 64 | 3 | 0xc02a5ffd |
| 6 | 348000000 | 60 | 3 | 0xe02b5ffd |
| 7 | 295000000 | 56 | 3 | 0xe02d5ffd |
| 8 | 220000000 | 52 | 1 | 0xc02f5ffd |

`qcom,bus-table-ddr` = 0, 0x209a8e, 0x2dc6c0, 0x5caf6a, 0x65ce03,
0x7cb163, 0xa3140c, 0xbdf5c2, 0xdbb3e5, 0xfbc520 (KB/s).

GMU frequency table (`qcom,gmu-freq-table`) = (220000000, 64), (550000000,
128).

## Firmware extracted from the factory images

`firmware/gpu/` in this repository:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `a740_sqe.fw` | 74804 | `2b49a172…` |
| `gmu_gen70200.bin` | 66844 | `1a2a419c…` (identical to the sheng pin) |
| `a740_zap.mbn` | 12088 | `b0a8ae4a…` |

The ZAP blob is reassembled from `a740_zap.elf` (header + segment 1),
zero-padded to 0x2000, then `a740_zap.b02` (segment 2). That reproduces the
same ELF segment layout as the sheng `a740_zap.mbn` (segments end at
0x2f38). The vendor `a740_zap.mdt/.b00/.b01` split does not concatenate
cleanly (the `.mdt` is truncated at 0xfcc), so it is not used.

Also extracted, not yet needed: `evass*` / `vpu*` (video), `wlan/qca_cld`
(WCN7850 qcacld firmware — vendor-only, cannot feed mainline ath12k).

## Memory map (runtime DT)

`/memory` regions (base, size): 0x80000000+0xe00000, 0x811d0000+0x56e30000,
0xd8140000+0x20000, 0xe7cb0000+0x18350000, 0x880000000+0x38700000,
0x8c0000000+0x140000000, 0xa00000000+0x200000000, 0x8b8900000+0x1e00000.

The low bank is fragmented; the only contiguous run large enough for
DarwinBoot is ~1.45 GiB at 0x811d0000. That is why `[payload.adt]
owned_memory_size` is 256 MiB and the ADT declares one 2 GiB range with
`owned_memory_excluded_ranges = 64`.
