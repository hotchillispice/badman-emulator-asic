/*
 * Badman Emulator: a tiny cycle-accurate programmable protocol processor.
 * See docs/architecture.md.
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

module tt_um_badman_emulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  wire [7:0] ui_s, uio_s;
  badman_sync #(.W(16)) u_sync (
      .clk  (clk),
      .rst_n(rst_n),
      .d    ({uio_in, ui_in}),
      .q    ({uio_s, ui_s})
  );

  // host <-> everything
  wire        imem_we, reg_we, ctl_we, ctl_run, ctl_reset, miso;
  wire [ 6:0] imem_waddr;
  wire [15:0] imem_wdata;
  wire [ 3:0] h_waddr, h_raddr;
  wire [ 7:0] h_wdata, h_rdata;

  // core <-> memories
  wire [ 6:0] pc;
  wire [15:0] instr;
  wire [ 3:0] ra_addr, rb_addr, c_waddr;
  wire [ 7:0] ra_data, rb_data, c_wdata;
  wire        c_we, running;
  wire [ 6:0] out_r;
  wire [ 7:0] bout, boe;

  badman_host_if u_host (
      .clk       (clk),
      .rst_n     (rst_n),
      .cs_n      (ui_s[7]),
      .sck       (ui_s[6]),
      .mosi      (ui_s[5]),
      .miso      (miso),
      .imem_we   (imem_we),
      .imem_waddr(imem_waddr),
      .imem_wdata(imem_wdata),
      .reg_we    (reg_we),
      .reg_waddr (h_waddr),
      .reg_wdata (h_wdata),
      .reg_raddr (h_raddr),
      .reg_rdata (h_rdata),
      .ctl_we    (ctl_we),
      .ctl_run   (ctl_run),
      .ctl_reset (ctl_reset),
      .running   (running),
      .pc        (pc)
  );

  badman_imem u_imem (
      .clk  (clk),
      .rst_n(rst_n),
      .we   (imem_we),
      .waddr(imem_waddr),
      .wdata(imem_wdata),
      .raddr(pc),
      .rdata(instr)
  );

  badman_regfile u_regs (
      .clk    (clk),
      .rst_n  (rst_n),
      .ra_addr(ra_addr),
      .ra_data(ra_data),
      .rb_addr(rb_addr),
      .rb_data(rb_data),
      .c_we   (c_we),
      .c_waddr(c_waddr),
      .c_wdata(c_wdata),
      .h_raddr(h_raddr),
      .h_rdata(h_rdata),
      .h_we   (reg_we),
      .h_waddr(h_waddr),
      .h_wdata(h_wdata)
  );

  badman_core u_core (
      .clk      (clk),
      .rst_n    (rst_n),
      .instr    (instr),
      .pc       (pc),
      .ra_addr  (ra_addr),
      .ra       (ra_data),
      .rb_addr  (rb_addr),
      .rb       (rb_data),
      .rf_we    (c_we),
      .rf_waddr (c_waddr),
      .rf_wdata (c_wdata),
      .ui_s     (ui_s),
      .uio_s    (uio_s),
      .ctl_we   (ctl_we),
      .ctl_run  (ctl_run),
      .ctl_reset(ctl_reset),
      .running  (running),
      .out_r    (out_r),
      .bout     (bout),
      .boe      (boe)
  );

  assign uo_out  = {miso, out_r};
  assign uio_out = bout;
  assign uio_oe  = boe;

  wire _unused = &{ena, 1'b0};

endmodule
