# Badman Emulator: architecture (spike 1)

A tiny single-cycle processor that drives and samples pins with exact,
cycle-counted timing. A host (microcontroller, FTDI, Raspberry Pi…) loads a program and
exchanges data with it over a small SPI port. Protocols are software, so new ones only
need a new program.

Spike 1 aims for a simple, predictable design that can be finished quickly. See
`decisions.md` for why each choice was made and what was rejected.

```
           host SPI (ui[7:5], uo[7])
                  │
          ┌───────▼────────┐  write imem / read+write regs / run+halt
          │  host_if       │─────────────────────────────┐
          └───────┬────────┘                             │
                  │                                      │
   ┌──────────────▼───────┐   ┌──────────┐   ┌───────────▼─┐
   │ imem 128 x 16 (flops)├──►│  core    │◄─►│ regfile     │
   └──────────────────────┘   │ PC,flags │   │ 16 x 8 bit  │
                              │ wait ctr │   └─────────────┘
   ui, uio_in ─► 2-FF sync ──►│          ├──► uo[6:0], uio_out, uio_oe (registered)
                              └──────────┘
```

## 1. Execution model (what makes it cycle-accurate)

- **Every instruction takes exactly 1 clock cycle.** That includes taken and untaken
  branches. There's no pipeline, cache or stall, except for the explicit wait instructions,
  whose length is defined exactly.
- `WAIT n` takes exactly `n` cycles (`n` = 1…4095; the assembler rejects 0, and the hardware runs it like 1).
  `WAITR rh, rl` takes exactly `{rh,rl}` cycles (16 bit, 0 behaves like 1).
- `WAITPIN` holds until the synchronised pin matches. It finishes in the first cycle the
  match is seen, so its length depends on the outside world, as it has to.
- **Outputs are registered.** A pin-writing instruction that runs in cycle *t* changes
  the pin at the clock edge that ends cycle *t*. So the gap between two pin changes is
  exactly the number of instructions/cycles between them.
- **Inputs pass through a 2-flop synchroniser.** An instruction sees an external pin
  value 2 to 3 cycles after it changes. The delay is fixed, so programs can allow for it.
- At 60 MHz, one cycle is 16.7 ns. For example, a 115200-baud UART bit is 521 cycles.

## 2. Programmer's model

| State | Size | Notes |
|---|---|---|
| `r0`…`r15` | 16 × 8 bit | General registers. The host can read and write them at any time (mailbox). |
| `PC` | 7 bit | 128-instruction program memory. |
| `Z`, `C` | 1 bit each | Zero and carry/not-borrow flags. |
| `OUT` | 7 bit | Drives `uo_out[6:0]`. |
| `BOUT`, `BOE` | 8 + 8 bit | Drive `uio_out` / `uio_oe` (1 = drive). |

**Pin numbering** (4-bit pin fields in instructions):

| Pin # | Write (output) | Read (input, synchronised) |
|---|---|---|
| 0–7 | `uo_out[0..7]` (pin 7 is the host MISO and ignores core writes) | `ui_in[0..7]` |
| 8–15 | `uio[0..7]` (`BOUT`/`BOE`) | `uio_in[0..7]` |

Writing a uo pin (0–6) just sets its level. Writing a uio pin (8–15) also sets its
output enable, which allows **open-drain** behaviour (needed for I2C): "drive 0" sets
`out=0, oe=1`, and "release" sets `oe=0` (an external pull-up then makes it 1).

## 3. Instruction set

16-bit instructions. Bits [15:12] are the opcode.

| Op | Mnemonic | Encoding [11:0] | Effect | Flags |
|---|---|---|---|---|
| 0 | `NOP` / `HALT` | `fn[11:8]`: 0 = NOP, 1 = HALT | HALT stops the core (`running`=0) | – |
| 1 | `LDI rd, imm8` | `rd[11:8] imm[7:0]` | rd ← imm | – |
| 2 | `ADDI rd, imm8` | `rd imm` | rd ← rd + imm (mod 256) | Z, C (carry out) |
| 3 | `CMPI rd, imm8` | `rd imm` | compute rd − imm, discard | Z (equal), C (rd ≥ imm) |
| 4 | `ALU fn rd, rs` | `rd[11:8] rs[7:4] fn[3:0]` | see below | see below |
| 5 | `Jcc addr` | `cc[11:8] addr[7:0]` | if cc: PC ← addr | – |
| 6 | `DJNZ rd, addr` | `rd addr` | rd ← rd − 1; if rd ≠ 0: PC ← addr | – |
| 7 | `WAIT n` | `n[11:0]` | stall n cycles in total | – |
| 8 | `WAITR rh, rl` | `rh[11:8] rl[7:4]` | stall {rh,rl} cycles in total | – |
| 9 | `WAITPIN pin, lvl` | `lvl[8] pin[3:0]` | stall until input pin == lvl | – |
| A | `PIN pin, act` | `act[5:4] pin[3:0]` | act: 0 = drive 0, 1 = drive 1, 2 = release (uio only), 3 = toggle | – |
| B | `SHOUT rd, pin, msb, od` | `rd[11:8] msb[7] od[6] pin[3:0]` | pin ← rd[7] (msb) or rd[0], then rd shifts left/right by 1 (0 shifted in). With `od`=1 on a uio pin, a 1 is output as *release*. | – |
| C | `SHIN rd, pin, msb` | `rd[11:8] msb[7] pin[3:0]` | msb: rd ← {rd[6:0], pin}; else rd ← {pin, rd[7:1]} | – |
| D | `PORTW port, rd` | `port[11:8] rd[7:4]` | port 0: OUT ← rd[6:0]; 1: BOUT ← rd; 2: BOE ← rd | – |
| E | `PORTR rd, port` | `rd[11:8] port[7:4]` | port 0: rd ← ui_in; 1: rd ← uio_in (synchronised) | – |
| F | – | reserved (runs as NOP) | | |

**ALU functions** (`fn`): 0 MOV (rd←rs), 1 ADD, 2 SUB (rd−rs), 3 AND, 4 OR, 5 XOR,
6 SHL (rd←rs<<1), 7 SHR (rd←rs>>1), 8 CMP (rd−rs, flags only), 9 NOT (rd←~rs),
10 TST (rd&rs, flags only). Every ALU fn sets Z from its result. ADD/SUB/CMP set C
(ADD: carry out; SUB/CMP: rd ≥ rs). The shifts put the bit shifted out into C.
Other fns leave C unchanged. Reserved fns 11–15 behave like NOP: no write, no flag change.

**Condition codes** (`cc`): 0 always (`JMP`), 1 `JZ`, 2 `JNZ`, 3 `JC`, 4 `JNC`.
Other values never jump.

## 4. Host interface and program loading

The core comes out of reset **halted**, with PC=0, all registers 0, all imem words 0 (NOP),
all outputs 0 and all uio pins released. The host then talks SPI mode 0 (CPOL=0,
CPHA=0, MSB first) on these pins:

| Pin | Signal |
|---|---|
| `ui_in[7]` | `HCS_N` (active-low chip select; going high ends the transaction) |
| `ui_in[6]` | `HSCK` (must stay below clk/8, e.g. ≤ 7.5 MHz at 60 MHz) |
| `ui_in[5]` | `HMOSI` |
| `uo_out[7]` | `HMISO` |

The host pins are sampled through the synchroniser by the system clock (oversampled),
so there's only one clock domain.

| Cmd | Bytes after cmd | Action |
|---|---|---|
| `0x01` | `addr`, `hi`, `lo` | imem[addr] ← {hi,lo} |
| `0x02` | `reg`, `val` | r[reg] ← val |
| `0x03` | `reg`, *dummy* | the reply to the dummy byte is r[reg] |
| `0x04` | `ctl` | bit0 = 1: run, 0: halt. bit1 = 1: also reset the core first (PC←0, flags←0) |
| `0x05` | *dummy*, *dummy* | the replies are `{running, 0…}` and `{0, PC}` |

Typical session: halt → write program → write any parameters to registers → `0x04 0x03`
(reset + run) → poll the status/mailbox registers → read the results.
If the host and the core write the same register in the same cycle, the host wins.
Programs should use a mailbox convention to avoid this (see the protocol examples).

## 5. Pin usage summary

| Pins | Use |
|---|---|
| `ui_in[4:0]` | general inputs (pins 0–4) |
| `ui_in[7:5]` | host SPI (the core can still read them as pins 5–7) |
| `uo_out[6:0]` | general outputs (pins 0–6) |
| `uo_out[7]` | host MISO |
| `uio[7:0]` | general bidirectional / open-drain (pins 8–15) |

Example programs use: UART TX = pin 0 out, RX = pin 0 in. SPI master: SCK = out 1,
MOSI = out 2, CS_N = out 3, MISO = in 1. I2C: SCL = uio pin 8, SDA = uio pin 9
(open-drain, external pull-ups).

## 6. Resets and clocking

- One clock domain (`clk`). A synchronous, active-low reset (`rst_n`) clears **every**
  flop, including program memory, registers and the synchroniser chains.
- `ena` is ignored.

## 7. Toolchain

- **Assembler:** `tools/bmasm.py` (syntax is in its docstring). `bmasm.py prog.s -o prog.hex --list`,
  or `from bmasm import assemble` in Python.
- **Tests:** `scripts/env.sh make -C test` (cocotb, through the real pins only), and
  `scripts/env.sh python -m pytest test/test_asm.py` (assembler encodings).
- **Example programs:** `examples/uart_tx.s`, `uart_rx.s`, `spi_master.s`, `i2c_master.s`. Each header lists its
  pins, mailbox registers and timing. Protocol tests: `test/test_uart.py`, `test_spi.py`, `test_i2c.py`.
