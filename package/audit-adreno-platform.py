#!/usr/bin/env python3
"""Generate the K70 (vermeer) GPU/GMU/SMMU platform inputs from this board's
device tree, in the shape the shared A740 generators expect.

The sheng version audits a pinned Linux DTS. This board already has an ADT
device tree (dts/vermeer.dts + dts/sm8550.dtsi) that carries the stock K70
register windows and OPP tables, so the audit compiles that instead. The
output file names stay sheng-* because prepare-sheng-gmu.py,
prepare-sheng-gpu-smmu.py and prepare-sheng-gmu-votes.py read those paths
unchanged; mark this board's kit name accordingly.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).absolute()
ROOT = HERE.parents[2]                      # assembled tree
DEVICE = Path(os.environ['UNIXNU_DEVICE']) if os.environ.get('UNIXNU_DEVICE') else HERE.resolve().parents[1]
SOURCE = DEVICE / 'dts' / 'vermeer.dts'
OUTPUT = ROOT / 'build' / 'adreno-firmware'
DTB = OUTPUT / 'sheng.dtb'


def run(command):
    return subprocess.check_output(command, text=True).strip()


def prop(node, name, kind='x'):
    return run(['fdtget', '-t', kind, str(DTB), node, name])


def cells(node, name):
    return [int(word, 16) for word in prop(node, name).split()]


def require(value, message):
    if not value:
        raise SystemExit(message)


def ranges(node):
    values = cells(node, 'reg')
    require(len(values) % 4 == 0, node + ': reg must be 64-bit address/size ranges')
    return [dict(base=(values[i] << 32) | values[i + 1], bytes=(values[i + 2] << 32) | values[i + 3])
            for i in range(0, len(values), 4)]


OUTPUT.mkdir(parents=True, exist_ok=True)
require(SOURCE.is_file(), f'missing board device tree: {SOURCE}')
subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-i', str(SOURCE.parent),
                '-o', str(DTB), str(SOURCE)],
               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

nodes = dict(gpu='/soc/gpu@3d00000', gmu='/soc/gmu@3d6a000', smmu='/soc/iommu@3da0000')
resources = {}
for name, node in nodes.items():
    resources[name] = dict(node=node, compatible=prop(node, 'compatible', 's'), ranges=ranges(node))

require(resources['gpu']['compatible'].startswith('qcom,adreno-43050a01'),
        'GPU compatible must be the A740 identity: ' + resources['gpu']['compatible'])
require(resources['gmu']['compatible'].startswith('qcom,adreno-gmu-740.1'),
        'GMU compatible must be the 740.1 identity: ' + resources['gmu']['compatible'])

smmu = cells(nodes['smmu'], 'phandle')[0]
gpu_iommus = cells(nodes['gpu'], 'iommus')
gmu_iommus = cells(nodes['gmu'], 'iommus')
require(gpu_iommus == [smmu, 0, 0, smmu, 1, 0], 'GPU streams 0/1 must bind the Adreno SMMU')
require(gmu_iommus == [smmu, 5, 0], 'GMU stream 5 must bind the Adreno SMMU')

zap = nodes['gpu'] + '/zap-shader'
reservation = '/reserved-memory/gpu-micro-code@9b09a000'
require(cells(zap, 'memory-region') == cells(reservation, 'phandle'), 'ZAP reservation phandle mismatch')
require(cells(reservation, 'reg') == [0, 0x9b09a000, 0, 0x2000], 'ZAP reservation must be 8 KiB at 0x9b09a000')
require(prop(zap, 'firmware-name', 's') == 'qcom/sm8550/vermeer/a740_zap.mbn',
        'ZAP firmware name must point at the K70 blob')

# The generators order windows by these names.
for window in ('gmu', 'rscc', 'gmu_pdc'):
    require(window in prop(nodes['gmu'], 'reg-names', 's').split(), 'GMU window missing: ' + window)
for window in ('kgsl_3d0_reg_memory', 'cx_mem'):
    require(window in prop(nodes['gpu'], 'reg-names', 's').split(), 'GPU window missing: ' + window)

report = dict(
    board_revision='vermeer',
    source=str(SOURCE.relative_to(DEVICE)) if SOURCE.is_relative_to(DEVICE) else str(SOURCE),
    compiled_dtb_sha256=hashlib.sha256(DTB.read_bytes()).hexdigest(),
    resources=resources,
    gpu_streams=[0, 1], gmu_stream=5, zap_reserved_bytes=8192,
    static_only=True, hardware_registers_observed=False,
    smmu_page_geometry_qualified=False, gmu_started=False,
    gpu_submission_qualified=False, metal_qualified=False)
(OUTPUT / 'sheng-platform.json').write_text(json.dumps(report, indent=2) + '\n')
print('PASS: vermeer GPU/GMU/SMMU windows, A740 identity, streams and ZAP binding')
print('      GMU ' + ' '.join('%s=0x%x+0x%x' % (w, r['base'], r['bytes'])
                             for w, r in zip(('gmu', 'rscc', 'gmu_pdc'), resources['gmu']['ranges'])))
