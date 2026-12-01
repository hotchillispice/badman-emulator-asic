# SPDX-License-Identifier: Apache-2.0
"""pytest checks of the protocol checkers themselves (no simulator).
Run: scripts/env.sh python -m pytest test/test_models.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from proto_models import uart_decode  # noqa: E402


def frame(byte, bit, stop=1):
    bits = [0] + [(byte >> i) & 1 for i in range(8)] + [stop]
    return [b for b in bits for _ in range(bit)]


def test_uart_decode_clean():
    bit = 10
    trace = [1] * 5 + frame(0x41, bit) + [1] * 3 + frame(0xFE, bit) + [1] * 20
    fr = uart_decode(trace, bit)
    assert [f.data for f in fr] == [0x41, 0xFE]
    assert all(f.framing_ok and not f.timing_errors for f in fr)


def test_uart_decode_flags_bad_stop_and_jitter():
    bit = 10
    bad_stop = [1] * 5 + frame(0x41, bit, stop=0) + [1] * 30
    assert not uart_decode(bad_stop, bit)[0].framing_ok
    jitter = [1] * 5 + frame(0x55, bit) + [1] * 20  # 0x55: an edge at every bit boundary
    jitter.insert(5 + 3 * bit, jitter[5 + 3 * bit])  # stretch bit 2 by one cycle
    f = uart_decode(jitter, bit, tol=0)[0]
    assert f.timing_errors, "1-cycle edge shift not detected"
    assert not uart_decode(jitter, bit, tol=1)[0].timing_errors
