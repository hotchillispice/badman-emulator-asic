# SPDX-License-Identifier: Apache-2.0
"""pytest unit tests for tools/bmasm.py. Run: scripts/env.sh python -m pytest test/test_asm.py
Expected encodings are worked out by hand from the table in docs/architecture.md."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from bmasm import AsmError, assemble  # noqa: E402

CASES = [
    ("NOP", 0x0000), ("HALT", 0x0100),
    ("LDI r3, 0x41", 0x1341), ("LDI r15, 'A'", 0x1F41),
    ("ADDI r1, -1", 0x21FF), ("CMPI r2, 10", 0x320A),
    ("MOV r1, r2", 0x4120), ("ADD r1, r2", 0x4121), ("SUB r3, r4", 0x4342),
    ("AND r1, r2", 0x4123), ("OR r1, r2", 0x4124), ("XOR r1, r2", 0x4125),
    ("SHL r1, r2", 0x4126), ("SHR r1", 0x4117), ("CMP r1, r2", 0x4128),
    ("NOT r1, r2", 0x4129), ("TST r1, r2", 0x412A),
    ("JMP 5", 0x5005), ("JZ 5", 0x5105), ("JNZ 5", 0x5205), ("JC 127", 0x537F), ("JNC 0", 0x5400),
    ("DJNZ r7, 3", 0x6703),
    ("WAIT 1", 0x7001), ("WAIT 4095", 0x7FFF),
    ("WAITR r1, r2", 0x8120),
    ("WAITPIN 0, 1", 0x9100), ("WAITPIN 9, 0", 0x9009),
    ("PIN 3, 1", 0xA013), ("PIN 3, 0", 0xA003), ("PIN 9, Z", 0xA029), ("PIN 9, T", 0xA039),
    ("SHOUT r1, 2", 0xB102), ("SHOUT r1, 2, MSB", 0xB182), ("SHOUT r1, 9, MSB, OD", 0xB1C9),
    ("SHOUT r1, 9, OD", 0xB149),
    ("SHIN r4, 1", 0xC401), ("SHIN r4, 1, MSB", 0xC481),
    ("PORTW OUT, r5", 0xD050), ("PORTW BOUT, r5", 0xD150), ("PORTW BOE, r5", 0xD250),
    ("PORTR r6, UI", 0xE600), ("PORTR r6, UIO", 0xE610),
    (".word 0xF123", 0xF123),
]


@pytest.mark.parametrize("src,word", CASES)
def test_encoding(src, word):
    assert assemble(src) == [word]


def test_labels_equ_expressions_comments():
    src = """
    .equ BIT, 520
    .equ TX 0          ; space-separated form
    start:  LDI r1, (1<<4)|2   // comment
            WAIT BIT/2 - 3
    loop:   DJNZ r1, loop
            JMP start
            PIN TX, 1
            LDI r2, ';'
    """
    assert assemble(src) == [0x1112, 0x7000 | 257, 0x6102, 0x5000, 0xA010, 0x123B]


@pytest.mark.parametrize("bad", [
    "LDI r16, 1", "LDI r1, 256", "LDI r1, -129", "WAIT 0", "WAIT 4096", "PIN 16, 1",
    "PIN 1, 2", "JMP nowhere", "FOO r1", "SHOUT r1, 2, MSB, LSB", "SHIN r1, 2, OD",
    "PORTW XYZ, r1", "x: NOP\nx: NOP", "LDI r1",
])
def test_errors(bad):
    with pytest.raises(AsmError):
        assemble(bad)


def test_imem_overflow():
    with pytest.raises(AsmError):
        assemble("NOP\n" * 129)
    assert len(assemble("NOP\n" * 128)) == 128


def test_defines_override_equ():
    src = ".equ N, 5\nWAIT N\n"
    assert assemble(src) == [0x7005]
    assert assemble(src, {"N": 9}) == [0x7009]
