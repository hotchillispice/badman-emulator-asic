/*
 * Badman Emulator: host SPI slave (mode 0, MSB first), oversampled by clk.
 * Inputs must already be synchronised. HSCK must be <= clk/8.
 *
 * Commands (one per CS_N-low transaction):
 *   0x01 addr hi lo   imem[addr] <= {hi,lo}
 *   0x02 reg val      r[reg] <= val
 *   0x03 reg xx       reply to xx = r[reg]
 *   0x04 ctl          bit0 run, bit1 reset core (PC, flags, wait counter)
 *   0x05 xx xx        replies = {running,7'b0}, {1'b0,PC}
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module badman_host_if (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cs_n,
    input  wire        sck,
    input  wire        mosi,
    output wire        miso,
    output reg         imem_we,
    output reg  [ 6:0] imem_waddr,
    output reg  [15:0] imem_wdata,
    output reg         reg_we,
    output reg  [ 3:0] reg_waddr,
    output reg  [ 7:0] reg_wdata,
    output wire [ 3:0] reg_raddr,
    input  wire [ 7:0] reg_rdata,
    output reg         ctl_we,
    output reg         ctl_run,
    output reg         ctl_reset,
    input  wire        running,
    input  wire [ 6:0] pc
);
  localparam CMD_WIMEM = 8'h01, CMD_WREG = 8'h02, CMD_RREG = 8'h03, CMD_CTL = 8'h04,
             CMD_STAT = 8'h05;

  reg       sck_d;
  reg [2:0] bitcnt;
  reg [2:0] bytecnt;  // bytes completed in this transaction (saturates at 7)
  reg [6:0] rx;  // the 8th bit is used directly from mosi
  reg [7:0] cmd, hi;
  reg [6:0] addr;  // imem needs 7 bits, registers 4
  reg [7:0] tx;
  reg       load_pend;

  wire       rise = ~cs_n & sck & ~sck_d;
  wire       fall = ~cs_n & ~sck & sck_d;
  wire [7:0] byte_in = {rx[6:0], mosi};

  assign reg_raddr = addr[3:0];
  assign miso      = tx[7];

  reg [7:0] reply;
  always @* begin
    reply = 8'h00;
    if (cmd == CMD_RREG && bytecnt == 3'd2) reply = reg_rdata;
    else if (cmd == CMD_STAT && bytecnt == 3'd1) reply = {running, 7'b0};
    else if (cmd == CMD_STAT && bytecnt == 3'd2) reply = {1'b0, pc};
  end

  always @(posedge clk) begin
    if (!rst_n) begin
      sck_d      <= 1'b0;
      bitcnt     <= 3'd0;
      bytecnt    <= 3'd0;
      rx         <= 7'h00;
      cmd        <= 8'h00;
      addr       <= 7'h00;
      hi         <= 8'h00;
      tx         <= 8'h00;
      load_pend  <= 1'b0;
      imem_we    <= 1'b0;
      imem_waddr <= 7'd0;
      imem_wdata <= 16'h0000;
      reg_we     <= 1'b0;
      reg_waddr  <= 4'd0;
      reg_wdata  <= 8'h00;
      ctl_we     <= 1'b0;
      ctl_run    <= 1'b0;
      ctl_reset  <= 1'b0;
    end else begin
      sck_d   <= sck;
      imem_we <= 1'b0;
      reg_we  <= 1'b0;
      ctl_we  <= 1'b0;
      if (cs_n) begin
        bitcnt    <= 3'd0;
        bytecnt   <= 3'd0;
        load_pend <= 1'b0;
        tx        <= 8'h00;
      end else begin
        if (rise) begin
          rx     <= byte_in[6:0];
          bitcnt <= bitcnt + 3'd1;
          if (bitcnt == 3'd7) begin
            load_pend <= 1'b1;
            if (bytecnt != 3'd7) bytecnt <= bytecnt + 3'd1;
            case (bytecnt)
              3'd0: cmd <= byte_in;
              3'd1: begin
                addr <= byte_in[6:0];
                if (cmd == CMD_CTL) begin
                  ctl_we    <= 1'b1;
                  ctl_run   <= byte_in[0];
                  ctl_reset <= byte_in[1];
                end
              end
              3'd2: begin
                hi <= byte_in;
                if (cmd == CMD_WREG) begin
                  reg_we    <= 1'b1;
                  reg_waddr <= addr[3:0];
                  reg_wdata <= byte_in;
                end
              end
              3'd3: begin
                if (cmd == CMD_WIMEM) begin
                  imem_we    <= 1'b1;
                  imem_waddr <= addr[6:0];
                  imem_wdata <= {hi, byte_in};
                end
              end
              default: ;
            endcase
          end
        end
        if (fall) begin
          if (load_pend) begin
            tx        <= reply;
            load_pend <= 1'b0;
          end else begin
            tx <= {tx[6:0], 1'b0};
          end
        end
      end
    end
  end
endmodule
