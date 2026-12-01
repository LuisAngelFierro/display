# SPDX-FileCopyrightText: © 2026 LuisAngelFierro
# SPDX-License-Identifier: Apache-2.0
"""Tests for the 8-digit display driver. They only use the chip pins, so the
same tests run on the RTL and on the gate-level netlist."""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

from display_model import CODE_B, DisplayModel, digit_pins, spi_frames, to_pins

SLOT = 2048  # clocks per digit


async def start(dut, ui=0):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())  # 10 MHz
    dut.ena.value = 1
    dut.ui_in.value = ui
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def drive(dut, seq):
    """Apply one ui_in value per clock, changing inputs on falling edges."""
    for v in seq:
        await FallingEdge(dut.clk)
        dut.ui_in.value = v


async def write(dut, addr, data, base=0):
    await drive(dut, spi_frames(addr, data, base=base))


async def setup_display(dut, digits, decode=0xFF, intensity=15, limit=7):
    await write(dut, 0xC, 1)
    await write(dut, 0x9, decode)
    await write(dut, 0xA, intensity)
    await write(dut, 0xB, limit)
    for i, d in enumerate(digits):
        await write(dut, i + 1, d)


async def scan(dut, cycles, every=16):
    """Sample (segments, digits) pins every few clocks."""
    out = []
    for _ in range(cycles // every):
        await ClockCycles(dut.clk, every)
        await ReadOnly()
        out.append((int(dut.uo_out.value), int(dut.uio_out.value)))
        await FallingEdge(dut.clk)
    return out


def active_digit(dig_pins):
    low = [k for k in range(8) if not dig_pins >> k & 1]
    return low[0] if len(low) == 1 else None


@cocotb.test()
async def test_code_b_digits(dut):
    """Code-B decoded digits appear on the right digit, with the decimal point."""
    await start(dut)
    values = [1, 2, 3, 4 | 0x80, 5, 0xA, 0xB, 0xF]
    await setup_display(dut, values)
    seen = set()
    for seg, dig in await scan(dut, 9 * SLOT):
        k = active_digit(dig)
        if dig == 0xFF:
            assert seg == 0, "segments must be off while no digit is selected"
            continue
        assert k is not None, f"more than one digit selected: {dig:08b}"
        assert seg == digit_pins(values[k], True), f"digit {k}: {seg:08b}"
        seen.add(k)
    assert seen == set(range(8))


@cocotb.test()
async def test_raw_segments(dut):
    """Without decoding, each data bit drives one segment (D6..D0 = A..G, D7 = DP)."""
    await start(dut)
    values = [1 << (6 - k) for k in range(7)] + [0x80]  # A, B, ..., G, DP
    await setup_display(dut, values, decode=0x00)
    for seg, dig in await scan(dut, 9 * SLOT):
        k = active_digit(dig)
        if k is not None:
            assert seg == (1 << k), f"digit {k} should light only pin {k}: {seg:08b}"


@cocotb.test()
async def test_intensity(dut):
    """Brightness: the digit is lit (2I+1)/32 of its slot."""
    await start(dut)
    await setup_display(dut, [8], limit=0)
    for level in (0, 7, 15):
        await write(dut, 0xA, level)
        samples = await scan(dut, 4 * SLOT, every=8)
        on = sum(1 for _, dig in samples if dig != 0xFF) / len(samples)
        expected = (2 * level + 1) / 32
        assert abs(on - expected) < 0.03, f"level {level}: {on:.3f} vs {expected:.3f}"


@cocotb.test()
async def test_scan_limit_shutdown_and_test(dut):
    """Scan limit, shutdown (all dark) and display test (every segment on)."""
    await start(dut)
    await setup_display(dut, [0, 1, 2, 3, 4, 5, 6, 7], limit=2)
    digits = {active_digit(d) for _, d in await scan(dut, 8 * SLOT)} - {None}
    assert digits == {0, 1, 2}

    await write(dut, 0xC, 0)  # shutdown
    assert all(s == 0 and d == 0xFF for s, d in await scan(dut, 3 * SLOT))

    await write(dut, 0xF, 1)  # display test overrides shutdown and scan limit
    lit = [(s, d) for s, d in await scan(dut, 9 * SLOT) if d != 0xFF]
    assert {active_digit(d) for _, d in lit} == set(range(8))
    assert all(s == 0xFF for s, _ in lit)


@cocotb.test()
async def test_inversion_and_demo(dut):
    """ui[3]/ui[4] invert the pins; ui[5] shows a count without SPI."""
    demo, inv = 0b1100000, 0b011000  # DEMO + all 8 digits
    await start(dut, ui=0b100000)  # DEMO alone: only digit 0, like the demo board
    single = {active_digit(d) for _, d in await scan(dut, 9 * SLOT)} - {None}
    assert single == {0}, single
    dut.ui_in.value = demo
    for seg, dig in await scan(dut, 9 * SLOT):
        k = active_digit(dig)
        if k is not None:
            assert seg in [to_pins(CODE_B[n], 0) for n in range(10)]
    first = {}
    for seg, dig in await scan(dut, 9 * SLOT):
        k = active_digit(dig)
        if k is not None:
            first[k] = [to_pins(CODE_B[n], 0) for n in range(10)].index(seg)
    base = first[0]
    assert all(first[k] == (base + k) % 10 for k in first), first

    dut.ui_in.value = demo | inv
    for seg, dig in await scan(dut, 3 * SLOT):
        if dig != 0x00:  # some digit is selected (active high now)
            assert bin(dig).count("1") == 1
            assert (~seg & 0xFF) in [to_pins(CODE_B[n], 0) for n in range(10)]


@cocotb.test()
async def test_matches_model(dut):
    """Random frames: the chip matches the Python model on every clock."""
    await start(dut)
    model = DisplayModel()
    rng = random.Random(2026)
    seq = []
    seq += spi_frames(0xC, 1) + spi_frames(0xB, 7) + spi_frames(0xA, 9)
    for _ in range(30):
        addr = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xA, 0xB, 0xD, 0xE])
        seq += spi_frames(addr, rng.randrange(256), half=rng.choice([2, 3, 5]))
        seq += [rng.choice([0, 0, 0b01000, 0b10000, 0b100000, 0b1100000])] * rng.randrange(1, 900)
    seq += [0] * (4 * SLOT)
    mismatches = 0
    for v in seq:  # start() returns right after a falling edge
        dut.ui_in.value = v
        exp = model.step(v)
        await RisingEdge(dut.clk)
        await ReadOnly()
        got = (int(dut.uo_out.value), int(dut.uio_out.value))
        if got != exp:
            mismatches += 1
            assert mismatches < 5, f"chip {got} vs model {exp}"
        await FallingEdge(dut.clk)
    assert mismatches == 0
    dut._log.info(f"{len(seq)} clocks identical to the model")
