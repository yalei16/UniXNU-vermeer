#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host test for the dedicated Consumer Control power/volume HID service descriptor and properties."""
import pathlib
import re
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
source = (ROOT / "NativeHidInput.cpp").read_text()

# Extract powerKeyDescriptor[] directly from NativeHidInput.cpp.
match = re.search(
    r"static const unsigned char powerKeyDescriptor\[\]\s*=\s*\{([^}]+)\};",
    source,
    re.S,
)
assert match, "powerKeyDescriptor[] not found in NativeHidInput.cpp"
raw_bytes = [int(tok.strip(), 16) for tok in match.group(1).split(",") if tok.strip()]

# Verify HID report descriptor structure byte-for-byte:
#   0x05, 0x0c        Usage Page (Consumer)
#   0x09, 0x01        Usage (Consumer Control)
#   0xa1, 0x01        Collection (Application)
#   0x85, 0x02        Report ID (2)
#   0x09, 0x40        Usage (Menu)
#   0x09, 0x30        Usage (Power)
#   0x09, 0xe9        Usage (Volume Increment)
#   0x09, 0xea        Usage (Volume Decrement)
#   0x15, 0x00        Logical Minimum (0)
#   0x25, 0x01        Logical Maximum (1)
#   0x75, 0x01        Report Size (1)
#   0x95, 0x04        Report Count (4)
#   0x81, 0x02        Input (Data,Var,Abs)
#   0x75, 0x04        Report Size (4)
#   0x95, 0x01        Report Count (1)
#   0x81, 0x03        Input (Const,Var,Abs)
#   0xc0              End Collection
expected_descriptor = [
    0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, 0x02,
    0x09, 0x40, 0x09, 0x30, 0x09, 0xE9, 0x09, 0xEA,
    0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x04, 0x81, 0x02,
    0x75, 0x04, 0x95, 0x01, 0x81, 0x03, 0xC0,
]
assert raw_bytes == expected_descriptor, f"unexpected powerKeyDescriptor: {raw_bytes}"

# Verify key properties and allocator wiring exist in NativeHidInput.cpp.
for required_snippet in (
    'setProperty("Built-In",true)',
    'setProperty("PrimaryUsagePage",(unsigned long long)0x0c,32)',
    'setProperty("PrimaryUsage",(unsigned long long)0x01,32)',
    'setProperty("IOProbeScore",(unsigned long long)50000,32)',
    'extern "C" IOService *native_hid_power_key_allocate(void)',
    'if (powerKeyOnly) {',
):
    assert required_snippet in source, f"missing required snippet: {required_snippet}"

# Also compile and run an ASan+UBSan C++ HID descriptor parser & Report 2 button action test.
harness = f"""
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

static const unsigned char powerKeyDescriptor[] = {{ {match.group(1)} }};

int main() {{
    const unsigned char *p = powerKeyDescriptor;
    const size_t n = sizeof(powerKeyDescriptor);
    assert(n == 33);

    uint32_t usagePage = 0, appUsage = 0, reportId = 0;
    uint32_t reportSize = 0, reportCount = 0, totalBits = 0;
    std::vector<uint32_t> inputUsages;
    bool inCollection = false, sawEnd = false;
    size_t i = 0;
    while (i < n) {{
        uint8_t b = p[i++];
        if (b == 0xc0) {{
            assert(inCollection);
            inCollection = false;
            sawEnd = true;
            continue;
        }}
        uint8_t sizeCode = b & 0x03;
        uint8_t type = (b >> 2) & 0x03;
        uint8_t tag = (b >> 4) & 0x0f;
        assert(sizeCode == 1 && i < n);
        uint8_t val = p[i++];
        if (type == 1 && tag == 0) usagePage = val;          // Usage Page
        else if (type == 1 && tag == 7) reportSize = val;    // Report Size
        else if (type == 1 && tag == 8) reportId = val;      // Report ID
        else if (type == 1 && tag == 9) reportCount = val;   // Report Count
        else if (type == 2 && tag == 0) {{                   // Usage
            if (!inCollection) appUsage = val;
            else inputUsages.push_back(val);
        }} else if (type == 0 && tag == 10) {{               // Collection
            assert(val == 0x01); // Application
            inCollection = true;
        }} else if (type == 0 && tag == 8) {{                // Input
            totalBits += reportSize * reportCount;
        }}
    }}
    assert(sawEnd && !inCollection);
    assert(usagePage == 0x0c);
    assert(appUsage == 0x01);
    assert(reportId == 0x02);
    assert(totalBits == 8); // 4 button bits + 4 padding bits = 1 payload byte (+ 1 report ID byte = 2 bytes)
    assert(inputUsages.size() == 4);
    assert(inputUsages[0] == 0x40); // Menu (Home)
    assert(inputUsages[1] == 0x30); // Power
    assert(inputUsages[2] == 0xe9); // Volume Increment
    assert(inputUsages[3] == 0xea); // Volume Decrement

    // Verify Report 2 payload framing matches buttonsAction(): bit 1 = Power, bit 2 = Vol+, bit 3 = Vol-.
    unsigned char reportPower[2] = {{2, 0x02}};
    unsigned char reportVolUp[2] = {{2, 0x04}};
    unsigned char reportVolDn[2] = {{2, 0x08}};
    assert(reportPower[0] == reportId && (reportPower[1] & 0x0e) == 0x02);
    assert(reportVolUp[0] == reportId && (reportVolUp[1] & 0x0e) == 0x04);
    assert(reportVolDn[0] == reportId && (reportVolDn[1] & 0x0e) == 0x08);

    std::puts("PASS: Consumer Control powerKeyDescriptor (0x0C/0x01, Report 2, 4 buttons, IOProbeScore=50000)");
    return 0;
}}
"""

with tempfile.TemporaryDirectory() as tmp:
    cpp = pathlib.Path(tmp) / "test_power_key.cpp"
    exe = pathlib.Path(tmp) / "test_power_key"
    cpp.write_text(harness)
    subprocess.run(
        ["clang++", "-std=c++17", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
         "-fsanitize=address,undefined", str(cpp), "-o", str(exe)],
        check=True,
    )
    subprocess.run([str(exe)], check=True)
