/*
 * Copyright (c) 2026 LuisAngelFierro
 * SPDX-License-Identifier: Apache-2.0
 *
 * Controlador de displays de 8 digitos por SPI (8-digit 7-segment display driver).
 *
 * A microcontroller sends 16-bit frames over a 3-wire serial port (DIN, CLK,
 * LOAD), MSB first, with the register map popularised by the MAX7219, so the
 * usual Arduino libraries work. The chip keeps 8 digit registers and scans up
 * to 8 common-cathode digits by multiplexing, with code-B decoding, 16
 * brightness levels, scan limit, shutdown and display test.
 *
 * Frame: bits [11:8] address, [7:0] data (bits [15:12] ignored), latched on
 * the rising edge of LOAD.
 *   0x0 no-op            0x1..0x8 digit 0..7       0x9 decode mode (1 bit per digit)
 *   0xA intensity [3:0]  0xB scan limit [2:0]      0xC shutdown (0 = off, 1 = run)
 *   0xF display test (1 = every segment on)
 * Digit data: D7 = DP, D6..D0 = segments A..G (or D3..D0 = code B when decoded).
 *
 * ui_in[0] DIN, ui_in[1] CLK, ui_in[2] LOAD (sampled with the system clock,
 *          serial clock up to clk/8)
 * ui_in[3] invert segment outputs (common-anode displays)
 * ui_in[4] invert digit outputs (digits active high)
 * ui_in[5] demo mode: shows a count with no microcontroller (digit 0 only)
 * ui_in[6] in demo mode, scan all 8 digits (rolling sequence)
 * uo_out   segments a, b, c, d, e, f, g, dp (active high by default)
 * uio_out  digit 0..7 select (active low by default)
 */

`default_nettype none

module tt_um_luisangelfierro_display8_itap (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  // ---------------------------------------------------------------- serial port
  // Two flip-flops against metastability, plus one more stage for edge
  // detection. DIN is taken one sample before the CLK edge is seen, so data
  // that changes right after the edge (zero hold time) is still read correctly.
  reg [2:0] s_din, s_clk, s_load;
  always @(posedge clk) begin
    if (!rst_n) begin
      s_din  <= 3'd0;
      s_clk  <= 3'd0;
      s_load <= 3'd0;
    end else begin
      s_din  <= {s_din[1:0], ui_in[0]};
      s_clk  <= {s_clk[1:0], ui_in[1]};
      s_load <= {s_load[1:0], ui_in[2]};
    end
  end
  wire clk_rise  = s_clk[1] & ~s_clk[2];
  wire load_rise = s_load[1] & ~s_load[2];

  reg [15:0] shreg;
  always @(posedge clk) begin
    if (!rst_n) shreg <= 16'd0;
    else if (clk_rise) shreg <= {shreg[14:0], s_din[2]};
  end

  // ------------------------------------------------------------------ registers
  wire [3:0] addr = shreg[11:8];
  wire [7:0] data = shreg[7:0];

  reg [63:0] digits;     // digit i at [8*i +: 8]
  reg [7:0]  decode;
  reg [3:0]  intensity;
  reg [2:0]  scan_limit;
  reg        running;     // 0 = shutdown
  reg        test;

  integer i;
  always @(posedge clk) begin
    if (!rst_n) begin
      digits     <= 64'd0;
      decode     <= 8'd0;
      intensity  <= 4'd0;
      scan_limit <= 3'd0;
      running    <= 1'b0;
      test       <= 1'b0;
    end else if (load_rise) begin
      for (i = 0; i < 8; i = i + 1)
        if (addr == i + 1) digits[8*i +: 8] <= data;
      case (addr)
        4'h9: decode     <= data;
        4'hA: intensity  <= data[3:0];
        4'hB: scan_limit <= data[2:0];
        4'hC: running    <= data[0];
        4'hF: test       <= data[0];
        default: ;
      endcase
    end
  end

  // ----------------------------------------------------------------- scanning
  // Each digit gets a slot of 2048 clocks, split in 32 parts of 64 clocks.
  // The digit is lit during the first 2*I+1 parts: (2I+1)/32 duty, I = 0..15.
  wire       demo  = ui_in[5];
  wire [2:0] limit = test ? 3'd7 : demo ? {3{ui_in[6]}} : scan_limit;
  wire [3:0] level = (demo || test) ? 4'd15 : intensity;

  reg [10:0] sub;
  reg [2:0]  dig;
  wire       slot_end = (sub == 11'h7FF);
  always @(posedge clk) begin
    if (!rst_n) begin
      sub <= 11'd0;
      dig <= 3'd0;
    end else begin
      sub <= sub + 11'd1;
      if (slot_end) dig <= (dig >= limit) ? 3'd0 : dig + 3'd1;
    end
  end

  // Demo mode: a digit 0..9 that advances every 4096 slots (about 0.84 s at
  // 10 MHz); digit k shows (value + k) mod 10.
  reg [11:0] slots;
  reg [3:0]  demo_val;
  always @(posedge clk) begin
    if (!rst_n) begin
      slots    <= 12'd0;
      demo_val <= 4'd0;
    end else if (slot_end) begin
      slots <= slots + 12'd1;
      if (slots == 12'hFFF) demo_val <= (demo_val == 4'd9) ? 4'd0 : demo_val + 4'd1;
    end
  end
  wire [4:0] demo_sum   = {1'b0, demo_val} + {2'b00, dig};
  wire [3:0] demo_digit = (demo_sum >= 5'd10) ? demo_sum[3:0] - 4'd10 : demo_sum[3:0];

  // Code B font, bits {A, B, C, D, E, F, G}: 0-9, '-', 'E', 'H', 'L', 'P', blank.
  function [6:0] code_b(input [3:0] c);
    case (c)
      4'h0: code_b = 7'b1111110;
      4'h1: code_b = 7'b0110000;
      4'h2: code_b = 7'b1101101;
      4'h3: code_b = 7'b1111001;
      4'h4: code_b = 7'b0110011;
      4'h5: code_b = 7'b1011011;
      4'h6: code_b = 7'b1011111;
      4'h7: code_b = 7'b1110000;
      4'h8: code_b = 7'b1111111;
      4'h9: code_b = 7'b1111011;
      4'hA: code_b = 7'b0000001;
      4'hB: code_b = 7'b1001111;
      4'hC: code_b = 7'b0110111;
      4'hD: code_b = 7'b0001110;
      4'hE: code_b = 7'b1100111;
      default: code_b = 7'b0000000;
    endcase
  endfunction

  wire [7:0] reg_d   = digits[8*dig +: 8];
  wire [6:0] abcdefg = test ? 7'b1111111 :
                       demo ? code_b(demo_digit) :
                       decode[dig] ? code_b(reg_d[3:0]) : reg_d[6:0];
  wire       dp      = test ? 1'b1 : demo ? 1'b0 : reg_d[7];
  wire       lit     = (running || test || demo) && (sub[10:6] <= {level, 1'b0});

  // Pins: uo_out = {dp, g, f, e, d, c, b, a}; digits active low by default.
  wire [7:0] seg_pins = lit ? {dp, abcdefg[0], abcdefg[1], abcdefg[2], abcdefg[3],
                                abcdefg[4], abcdefg[5], abcdefg[6]} : 8'h00;
  wire [7:0] dig_pins = lit ? ~(8'd1 << dig) : 8'hFF;

  reg [7:0] seg_q, dig_q;
  always @(posedge clk) begin
    if (!rst_n) begin
      seg_q <= 8'h00;
      dig_q <= 8'hFF;
    end else begin
      seg_q <= seg_pins ^ {8{ui_in[3]}};
      dig_q <= dig_pins ^ {8{ui_in[4]}};
    end
  end

  assign uo_out  = seg_q;
  assign uio_out = dig_q;
  assign uio_oe  = 8'hFF;

  wire _unused = &{ena, uio_in, ui_in[7], shreg[15:12], 1'b0};

endmodule
