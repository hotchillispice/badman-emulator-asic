/*
 * Badman Emulator: 2-flop input synchroniser.
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module badman_sync #(
    parameter W = 16
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [W-1:0] d,
    output reg  [W-1:0] q
);
  reg [W-1:0] meta;
  always @(posedge clk) begin
    if (!rst_n) begin
      meta <= {W{1'b0}};
      q    <= {W{1'b0}};
    end else begin
      meta <= d;
      q    <= meta;
    end
  end
endmodule
