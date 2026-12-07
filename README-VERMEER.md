# UniXNU for Redmi K70 (vermeer) — macOS 27 task tree

This tree is the **sheng (Xiaomi Pad 6S Pro) macOS port re-targeted to the
Redmi K70**. The two boards share SM8550 (same Adreno 740, same WCN7850,
same UFS controller), and sheng is the only public device that has macOS 27
running on that SoC — so sheng supplies the homework and vermeer supplies the
board values.

Read `../../K70_MACOS_PORT_2026-12-07.md` (workspace root) for the full
analysis, evidence and runbook. This file is only the repo-level status.

## What is already re-targeted

| Item | Value / file | Source |
| --- | --- | --- |
| Board identity | `vermeer`, `Redmi K70`, macOS 27.3 profile | `board.toml` |
| ADT device tree | `dts/vermeer.dts` | stock ABL DT + Linux panel work |
| userdata geometry | LBA 2570304 … 115933951, 4 KiB LBAs | measured on the phone (qusno1 port) |
| Boot-image DT | stock ABL blob `firmware/dtb/vermeer.dtb` | pulled from HyperOS |
| Firmware platform | `vermeerPkg` in `uefi-vermeer` | yyx2025/uefi-vermeer, UEFI menu verified on hardware |
| macOS defconfig | `configs/vermeer_macos_defconfig` | sheng's macOS defconfig, unchanged |
| ADT window | 256 MiB inside the 2 GiB low bank | measured by the K70 community port |
| CPU topology | 3×A510 E, 4×A7xx P, X3 | stock vermeer DT |

## What is NOT re-targeted yet (build will stop here)

1. **GPU input scripts still say `sheng`.**
   `fetch-sheng-dts.py`, `prepare-sheng-gmu.py`, `prepare-sheng-gpu-smmu.py`,
   `prepare-sheng-gmu-votes.py`, `build-adreno740-kits.py` and
   `package/audit-adreno-platform.py` compile the *sheng Linux DTS* and assert
   sheng's ZAP firmware name. They will fail before linking.
   The vermeer register windows are already in `dts/vermeer.dts`
   (gmu 0x3d68000+0x37000, rscc 0x3d40000, gmu_pdc 0xb280000, cx_mem
   0x3d9e000), but the generators must be forked to read
   `build/adreno-firmware/vermeer.dtb` and the vermeer ZAP firmware
   (`qcom/sm8550/vermeer/a740_zap.mbn`, extract from the factory image).
2. **Touch is the wrong controller.** sheng's `ShengNovatekTouch` drives a
   Novatek NT36532E; the K70 has a **Goodix GT9916S** (I²C 0x5d, IRQ 25,
   reset GPIO 24). `firmware/novatek/*` and `sheng-touch` are inert here.
   A GT9916S driver has to be written or ported (see the plan, §7).
3. **Audio is not inventoried.** sheng's routes are `cs35l43` + AudioReach
   for a tablet; the K70 codec/amp wiring is unknown. Keep `audio=0` until
   measured.
4. **Panel.** K70 has a 1440×3200 `n11_42_02_0a` (some units report N81A)
   **video-mode** panel. ABL keeps scanning out, so GOP/legacy display works
   without a macOS DSI driver. Do not enable `VERMEER_VENDOR_HW=1`.
5. **Battery/charger/power** are sheng services; they are not selected here.

## Do not flash this as-is

`board.toml` is structurally valid (it parses as TOML) but the kernel step
will stop at the GPU archives until item 1 is done. The storage/display/
USB-only milestone is reached by removing `Adreno740`, `AdrenoMetal`,
`AdrenoMetal`'s archives and the corresponding kernel arguments — but then
`build-gop-legacy-display-27.py` still requires the `Ath12kWifi`,
`QcaBluetooth` and `QcomIris` component directories, so keep those components
selected even if the drivers are not used.
