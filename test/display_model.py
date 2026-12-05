# SPDX-FileCopyrightText: © 2026 LuisAngelFierro
# SPDX-License-Identifier: Apache-2.0
"""Cycle-exact Python model of tt_um_luisangelfierro_display8_itap.

step(ui_in) advances one clock edge with the given inputs and returns the
registered outputs (uo_out, uio_out) right after that edge, exactly like the
Verilog. The tests compare the chip with this model cycle by cycle.
"""

# Code B font, bits {A, B, C, D, E, F, G} (A is the most significant bit).
CODE_B = [
    0b1111110, 0b0110000, 0b1101101, 0b1111001, 0b0110011, 0b1011011,
    0b1011111, 0b1110000, 0b1111111, 0b1111011, 0b0000001, 0b1001111,
    0b0110111, 0b0001110, 0b1100111, 0b0000000,
]
CODE_B_CHARS = "0123456789-EHLP "


def to_pins(abcdefg, dp):
    """{A..G} + DP -> uo_out bits {dp, g, f, e, d, c, b, a}."""
    pins = 0
    for k in range(7):  # k = 0 is segment A
        if abcdefg >> (6 - k) & 1:
            pins |= 1 << k
    return pins | (dp << 7)


def digit_pins(data, decoded):
    """uo_out pattern for one digit register (before blanking/inversion)."""
    seg = CODE_B[data & 0xF] if decoded else data & 0x7F
    return to_pins(seg, data >> 7 & 1)


class DisplayModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.s_din = self.s_clk = self.s_load = 0
        self.shreg = 0
        self.digits = [0] * 8
        self.decode = 0
        self.intensity = 0
        self.scan_limit = 0
        self.running = 0
        self.test = 0
        self.sub = 0
        self.dig = 0
        self.slots = 0
        self.demo_val = 0
        self.seg_q = 0x00
        self.dig_q = 0xFF

    def step(self, ui):
        clk_rise = (self.s_clk >> 1 & 1) and not (self.s_clk >> 2 & 1)
        load_rise = (self.s_load >> 1 & 1) and not (self.s_load >> 2 & 1)

        # combinational outputs from the current state
        demo = ui >> 5 & 1
        limit = 7 if self.test else (7 if ui >> 6 & 1 else 0) if demo else self.scan_limit
        level = 15 if (demo or self.test) else self.intensity
        d = self.dig
        reg_d = self.digits[d]
        if self.test:
            seg, dp = 0x7F, 1
        elif demo:
            seg, dp = CODE_B[(self.demo_val + d) % 10], 0
        elif self.decode >> d & 1:
            seg, dp = CODE_B[reg_d & 0xF], reg_d >> 7 & 1
        else:
            seg, dp = reg_d & 0x7F, reg_d >> 7 & 1
        lit = (self.running or self.test or demo) and (self.sub >> 6) <= 2 * level
        seg_pins = to_pins(seg, dp) if lit else 0
        dig_pins = (~(1 << d) & 0xFF) if lit else 0xFF
        seg_q = seg_pins ^ (0xFF if ui >> 3 & 1 else 0)
        dig_q = dig_pins ^ (0xFF if ui >> 4 & 1 else 0)

        # next state
        shreg = self.shreg
        if clk_rise:
            shreg = ((self.shreg << 1) | (self.s_din >> 2 & 1)) & 0xFFFF
        if load_rise:
            addr, data = self.shreg >> 8 & 0xF, self.shreg & 0xFF
            if 1 <= addr <= 8:
                self.digits[addr - 1] = data
            elif addr == 0x9:
                self.decode = data
            elif addr == 0xA:
                self.intensity = data & 0xF
            elif addr == 0xB:
                self.scan_limit = data & 7
            elif addr == 0xC:
                self.running = data & 1
            elif addr == 0xF:
                self.test = data & 1
        slot_end = self.sub == 0x7FF
        if slot_end:
            if self.slots == 0xFFF:
                self.demo_val = 0 if self.demo_val == 9 else self.demo_val + 1
            self.slots = (self.slots + 1) & 0xFFF
        if slot_end:
            self.dig = 0 if self.dig >= limit else self.dig + 1
        self.sub = (self.sub + 1) & 0x7FF
        self.shreg = shreg
        self.s_din = ((self.s_din << 1) | (ui & 1)) & 7
        self.s_clk = ((self.s_clk << 1) | (ui >> 1 & 1)) & 7
        self.s_load = ((self.s_load << 1) | (ui >> 2 & 1)) & 7
        self.seg_q, self.dig_q = seg_q, dig_q
        return seg_q, dig_q


def spi_frames(addr, data, half=4, base=0):
    """Per-cycle ui_in values that send one 16-bit frame and latch it.

    base holds the other ui_in bits (inversion, demo). LOAD is low while
    shifting and goes high at the end, like CS on a microcontroller.
    """
    word = (addr & 0xF) << 8 | (data & 0xFF)
    seq = []
    for bit in range(15, -1, -1):
        din = word >> bit & 1
        seq += [base | din] * half              # CLK low, data set up
        seq += [base | din | 0b010] * half      # CLK high: shifted in
    seq += [base] * half
    seq += [base | 0b100] * half                # LOAD rising edge latches
    seq += [base] * half
    return seq
