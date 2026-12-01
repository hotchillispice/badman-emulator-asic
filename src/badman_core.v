/*
 * Badman Emulator: single-cycle core. Every instruction takes 1 cycle; WAIT/WAITR stall for
 * an exact count; WAITPIN stalls until a pin matches. See docs/architecture.md.
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none

module badman_core (
    input  wire        clk,
    input  wire        rst_n,
    // program memory
    input  wire [15:0] instr,
    output reg  [ 6:0] pc,
    // register file
    output wire [ 3:0] ra_addr,
    input  wire [ 7:0] ra,
    output wire [ 3:0] rb_addr,
    input  wire [ 7:0] rb,
    output wire        rf_we,
    output wire [ 3:0] rf_waddr,
    output reg  [ 7:0] rf_wdata,
    // synchronised inputs
    input  wire [ 7:0] ui_s,
    input  wire [ 7:0] uio_s,
    // host control
    input  wire        ctl_we,
    input  wire        ctl_run,
    input  wire        ctl_reset,
    output reg         running,
    // pins
    output reg  [ 6:0] out_r,
    output reg  [ 7:0] bout,
    output reg  [ 7:0] boe
);
  localparam OP_SYS = 4'h0, OP_LDI = 4'h1, OP_ADDI = 4'h2, OP_CMPI = 4'h3, OP_ALU = 4'h4,
             OP_JCC = 4'h5, OP_DJNZ = 4'h6, OP_WAIT = 4'h7, OP_WAITR = 4'h8, OP_WAITPIN = 4'h9,
             OP_PIN = 4'hA, OP_SHOUT = 4'hB, OP_SHIN = 4'hC, OP_PORTW = 4'hD, OP_PORTR = 4'hE;

  localparam ACT_LO = 2'd0, ACT_HI = 2'd1, ACT_REL = 2'd2, ACT_TGL = 2'd3;

  reg z, c;
  reg [15:0] wait_cnt;

  wire [3:0] op = instr[15:12];
  wire [3:0] fa = instr[11:8];
  wire [3:0] fb = instr[7:4];
  wire [3:0] fc = instr[3:0];
  wire [7:0] imm8 = instr[7:0];

  assign ra_addr  = fa;
  assign rb_addr  = fb;
  assign rf_waddr = fa;

  wire pin_in = fc[3] ? uio_s[fc[2:0]] : ui_s[fc[2:0]];

  // ---------------- decode / execute (combinational) ----------------
  reg        wr, nz, nc, adv, jump, halt, pin_en, portw_en, wait_load;
  reg [ 1:0] pin_act;
  reg [ 7:0] res;
  reg [ 8:0] sum;
  reg [15:0] wait_n;
  reg        sbit;

  always @* begin
    wr        = 1'b0;
    rf_wdata  = 8'h00;
    nz        = z;
    nc        = c;
    adv       = 1'b1;
    jump      = 1'b0;
    halt      = 1'b0;
    pin_en    = 1'b0;
    pin_act   = ACT_LO;
    portw_en  = 1'b0;
    wait_load = 1'b0;
    wait_n    = 16'd0;
    res       = 8'h00;
    sum       = 9'd0;
    sbit      = 1'b0;
    case (op)
      OP_SYS: begin
        if (fa == 4'd1) begin
          halt = 1'b1;
          adv  = 1'b0;
        end
      end
      OP_LDI: begin
        wr       = 1'b1;
        rf_wdata = imm8;
      end
      OP_ADDI: begin
        sum      = {1'b0, ra} + {1'b0, imm8};
        wr       = 1'b1;
        rf_wdata = sum[7:0];
        nz       = (sum[7:0] == 8'h00);
        nc       = sum[8];
      end
      OP_CMPI: begin
        nz = (ra == imm8);
        nc = (ra >= imm8);
      end
      OP_ALU: begin
        case (fc)
          4'd0: begin res = rb; wr = 1'b1; nz = (res == 0); end
          4'd1: begin
            sum = {1'b0, ra} + {1'b0, rb};
            res = sum[7:0]; wr = 1'b1; nz = (res == 0); nc = sum[8];
          end
          4'd2: begin res = ra - rb; wr = 1'b1; nz = (res == 0); nc = (ra >= rb); end
          4'd3: begin res = ra & rb; wr = 1'b1; nz = (res == 0); end
          4'd4: begin res = ra | rb; wr = 1'b1; nz = (res == 0); end
          4'd5: begin res = ra ^ rb; wr = 1'b1; nz = (res == 0); end
          4'd6: begin res = {rb[6:0], 1'b0}; wr = 1'b1; nz = (res == 0); nc = rb[7]; end
          4'd7: begin res = {1'b0, rb[7:1]}; wr = 1'b1; nz = (res == 0); nc = rb[0]; end
          4'd8: begin res = ra - rb; nz = (res == 0); nc = (ra >= rb); end
          4'd9: begin res = ~rb; wr = 1'b1; nz = (res == 0); end
          4'd10: begin res = ra & rb; nz = (res == 0); end
          default: ;
        endcase
        rf_wdata = res;
      end
      OP_JCC: begin
        case (fa)
          4'd0: jump = 1'b1;
          4'd1: jump = z;
          4'd2: jump = ~z;
          4'd3: jump = c;
          4'd4: jump = ~c;
          default: jump = 1'b0;
        endcase
      end
      OP_DJNZ: begin
        res      = ra - 8'd1;
        wr       = 1'b1;
        rf_wdata = res;
        jump     = (res != 8'h00);
      end
      OP_WAIT, OP_WAITR: begin
        wait_n = (op == OP_WAIT) ? {4'd0, instr[11:0]} : {ra, rb};
        if (wait_n > 16'd1) begin
          wait_load = 1'b1;
          adv       = 1'b0;
        end
      end
      OP_WAITPIN: begin
        if (pin_in != instr[8]) adv = 1'b0;
      end
      OP_PIN: begin
        pin_en  = 1'b1;
        pin_act = instr[5:4];
      end
      OP_SHOUT: begin
        sbit     = instr[7] ? ra[7] : ra[0];
        wr       = 1'b1;
        rf_wdata = instr[7] ? {ra[6:0], 1'b0} : {1'b0, ra[7:1]};
        pin_en   = 1'b1;
        if (instr[6] && fc[3]) pin_act = sbit ? ACT_REL : ACT_LO;
        else pin_act = sbit ? ACT_HI : ACT_LO;
      end
      OP_SHIN: begin
        wr       = 1'b1;
        rf_wdata = instr[7] ? {ra[6:0], pin_in} : {pin_in, ra[7:1]};
      end
      OP_PORTW: portw_en = 1'b1;
      OP_PORTR: begin
        wr       = 1'b1;
        rf_wdata = (fb == 4'd0) ? ui_s : (fb == 4'd1) ? uio_s : 8'h00;
      end
      default: ;  // reserved: NOP
    endcase
  end

  wire       idle = (wait_cnt == 16'd0);
  wire       exec = running & idle & ~ctl_we;
  wire [6:0] pc_inc = pc + 7'd1;

  assign rf_we = exec & wr;

  // ---------------- state update ----------------
  always @(posedge clk) begin
    if (!rst_n) begin
      pc       <= 7'd0;
      running  <= 1'b0;
      z        <= 1'b0;
      c        <= 1'b0;
      wait_cnt <= 16'd0;
      out_r    <= 7'd0;
      bout     <= 8'd0;
      boe      <= 8'd0;
    end else if (ctl_we) begin
      running <= ctl_run;
      if (ctl_reset) begin
        pc       <= 7'd0;
        z        <= 1'b0;
        c        <= 1'b0;
        wait_cnt <= 16'd0;
      end
    end else if (running) begin
      if (!idle) begin
        wait_cnt <= wait_cnt - 16'd1;
        if (wait_cnt == 16'd1) pc <= pc_inc;
      end else begin
        pc <= jump ? imm8[6:0] : adv ? pc_inc : pc;
        z  <= nz;
        c  <= nc;
        if (halt) running <= 1'b0;
        if (wait_load) wait_cnt <= wait_n - 16'd1;
        if (pin_en) begin
          if (!fc[3]) begin
            if (fc[2:0] != 3'd7) begin
              case (pin_act)
                ACT_LO:  out_r[fc[2:0]] <= 1'b0;
                ACT_HI:  out_r[fc[2:0]] <= 1'b1;
                ACT_TGL: out_r[fc[2:0]] <= ~out_r[fc[2:0]];
                default: ;  // release: no effect on output-only pins
              endcase
            end
          end else begin
            case (pin_act)
              ACT_LO: begin
                bout[fc[2:0]] <= 1'b0;
                boe[fc[2:0]]  <= 1'b1;
              end
              ACT_HI: begin
                bout[fc[2:0]] <= 1'b1;
                boe[fc[2:0]]  <= 1'b1;
              end
              ACT_REL: boe[fc[2:0]] <= 1'b0;
              default: begin
                bout[fc[2:0]] <= ~bout[fc[2:0]];
                boe[fc[2:0]]  <= 1'b1;
              end
            endcase
          end
        end
        if (portw_en) begin
          case (fa)
            4'd0: out_r <= rb[6:0];
            4'd1: bout <= rb;
            4'd2: boe <= rb;
            default: ;
          endcase
        end
      end
    end
  end
endmodule
