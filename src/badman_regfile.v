/*
 * Badman Emulator: 16 x 8-bit register file.
 * Two core read ports, one core write port, one host read port, one host write port.
 * Host write wins when both write the same register in the same cycle.
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module badman_regfile (
    input  wire       clk,
    input  wire       rst_n,
    // core
    input  wire [3:0] ra_addr,
    output wire [7:0] ra_data,
    input  wire [3:0] rb_addr,
    output wire [7:0] rb_data,
    input  wire       c_we,
    input  wire [3:0] c_waddr,
    input  wire [7:0] c_wdata,
    // host
    input  wire [3:0] h_raddr,
    output wire [7:0] h_rdata,
    input  wire       h_we,
    input  wire [3:0] h_waddr,
    input  wire [7:0] h_wdata
);
  reg [8*16-1:0] regs;

  genvar i;
  generate
    for (i = 0; i < 16; i = i + 1) begin : g_reg
      always @(posedge clk) begin
        if (!rst_n) regs[i*8+:8] <= 8'h00;
        else if (h_we && h_waddr == i) regs[i*8+:8] <= h_wdata;
        else if (c_we && c_waddr == i) regs[i*8+:8] <= c_wdata;
      end
    end
  endgenerate

  assign ra_data = regs[ra_addr*8+:8];
  assign rb_data = regs[rb_addr*8+:8];
  assign h_rdata = regs[h_raddr*8+:8];
endmodule
