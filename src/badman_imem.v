/*
 * Badman Emulator: program memory, 128 x 16 flops, combinational read, reset to 0 (NOP).
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module badman_imem (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        we,
    input  wire [ 6:0] waddr,
    input  wire [15:0] wdata,
    input  wire [ 6:0] raddr,
    output wire [15:0] rdata
);
  reg [16*128-1:0] mem;

  genvar i;
  generate
    for (i = 0; i < 128; i = i + 1) begin : g_word
      always @(posedge clk) begin
        if (!rst_n) mem[i*16+:16] <= 16'h0000;
        else if (we && waddr == i) mem[i*16+:16] <= wdata;
      end
    end
  endgenerate

  assign rdata = mem[raddr*16+:16];
endmodule
