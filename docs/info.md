## How it works

A display driver for up to 8 seven-segment digits (or an 8x8 LED matrix), the kind of chip used in clocks,
scoreboards, meters and signs. A microcontroller sends 16-bit frames over a 3-wire serial port and the chip does the
rest: it stores one byte per digit and lights the digits one after another fast enough (about 600 full scans per
second at 10 MHz) that the eye sees all of them at once.

The serial protocol and register map follow the widely used MAX7219, so existing libraries (for example LedControl
on Arduino) can drive it:

| Address | Register | Data |
|---|---|---|
| 0x0 | No-op | - |
| 0x1-0x8 | Digit 0-7 | D7 = DP, D6..D0 = segments A..G, or D3..D0 = code B when decoded |
| 0x9 | Decode mode | one bit per digit: 1 = code B (0-9, -, E, H, L, P, blank) |
| 0xA | Intensity | 0-15, duty (2I+1)/32 |
| 0xB | Scan limit | digits 0..N are shown |
| 0xC | Shutdown | 0 = off, 1 = normal operation |
| 0xF | Display test | 1 = every segment on |

Bits are shifted in MSB first on the rising edge of CLK while LOAD is low; the last 16 bits are latched on the rising
edge of LOAD. The inputs are sampled with the system clock, so the serial clock must be at most clk/8 (1.25 MHz at
10 MHz). After reset the chip is in shutdown with all registers at zero.

Extra pins make it easy to use: `ui[3]` inverts the segment outputs and `ui[4]` inverts the digit outputs (for
common-anode displays or transistor drivers), and `ui[5]` starts a demo that counts 0-9 on digit 0 with no microcontroller at all (add `ui[6]` to scan all 8
digits with a rolling sequence).

The design is verified clock by clock against a Python model (`test/display_model.py`).

## How to test

1. Set the clock to 10 MHz and reset.
2. Quick check without a microcontroller: turn on `ui[5]` (DEMO). The 7-segment display of the demo board (digit 0)
   counts 0-9. With `ui[6]` also on, a multiplexed 8-digit display shows a rolling sequence.
3. With a microcontroller: connect DIN, CLK and LOAD to `ui[0]`, `ui[1]`, `ui[2]` and send, for example,
   `0x0C01` (run), `0x0B07` (8 digits), `0x09FF` (decode all), `0x0A08` (medium brightness), then `0x0101` ...
   `0x0808` to show 12345678.

## External hardware

- Optional: up to 8 common-cathode seven-segment digits, with segments on `uo[7:0]` (through resistors) and digit
  commons on `uio[7:0]` (active low, through transistors for full brightness).
- Optional: any microcontroller with SPI or three GPIOs (Arduino, ESP32, the demo board RP2350).
