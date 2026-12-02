<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

Badman Emulator is a tiny programmable processor for reading and driving pins with exact,
cycle-counted timing. Protocols such as UART, SPI and I2C are software running on it, so it can
also emulate protocols nobody planned for. (Spike 1: an early prototype.)

**Core.** A single-cycle, unpipelined processor:

- Every instruction, including taken branches, takes exactly one clock cycle.
- `WAIT n` (1–4095) and `WAITR rh, rl` (16-bit count from two registers) stall for exactly that many
  cycles. `WAITPIN pin, level` stalls until an input pin matches.
- Pin outputs are registered: a pin changes at the clock edge that ends the instruction writing it.
  The gap between two pin changes therefore equals the number of cycles between their instructions.
- All inputs pass through a 2-flop synchroniser (a fixed 2–3 cycle delay).

**Programmer's model.**

- 16 general registers `r0`–`r15` (8 bit). The host can read and write them at any time, so they
  double as the mailbox for exchanging data with the program.
- A 128-word × 16-bit program memory.
- Z and C flags.

**Instruction set** (16-bit words, 4-bit opcode):

| Group | Instructions |
|---|---|
| Data | `LDI rd, imm8`, `ADDI rd, imm8`, `CMPI rd, imm8`, ALU `MOV ADD SUB AND OR XOR SHL SHR CMP NOT TST rd, rs` |
| Control | `JMP/JZ/JNZ/JC/JNC addr`, `DJNZ rd, addr`, `NOP`, `HALT` |
| Timing | `WAIT n`, `WAITR rh, rl`, `WAITPIN pin, level` |
| Pins | `PIN pin, 0/1/Z/T` (drive low / high / release / toggle), `SHOUT rd, pin, MSB/LSB[, OD]` (shift one register bit out to a pin), `SHIN rd, pin, MSB/LSB` (shift one pin bit into a register), `PORTW OUT/BOUT/BOE, rs`, `PORTR rd, UI/UIO` |

**Pin numbering in instructions:**

- Pins 0–7 are `uo_out` (outputs) and `ui_in` (inputs).
- Pins 8–15 are the bidirectional `uio` pins.
- Writing a `uio` pin also sets its output enable. "Release" (Z) turns the driver off, which gives
  open-drain operation with external pull-ups (used for I2C). `SHOUT ... OD` sends a 1 as "release".

**Host interface (program loading and data).** An SPI slave (mode 0, MSB first) on `ui[7]` CS_N,
`ui[6]` SCK, `ui[5]` MOSI and `uo[7]` MISO. It is oversampled by the system clock, so SCK must be at
most clk/8. One command per CS_N-low transaction:

| Command | Bytes after the command | Action |
|---|---|---|
| `0x01` | addr, hi, lo | write program word |
| `0x02` | reg, value | write register |
| `0x03` | reg, dummy | the reply to the dummy byte is the register value |
| `0x04` | ctl | bit 0: run (1) / halt (0); bit 1: reset PC and flags first |
| `0x05` | dummy, dummy | replies `{running, 0…}` and `{0, PC}` |

After reset everything is 0: the core is halted, program memory is all NOPs, outputs are low and
the `uio` pins are released.

Full documentation lives in the repository: `docs/architecture.md`, the assembler `tools/bmasm.py`,
and the example programs in `examples/`.

## How to test

1. Hold `rst_n` low for a few clocks with the clock running (TT default 50 MHz), then release it.
2. Connect a host (the demo board's RP2040, an FTDI adapter or any microcontroller) to the host SPI
   pins: CS_N = `ui[7]`, SCK = `ui[6]`, MOSI = `ui[5]`, MISO = `uo[7]`. Use SPI mode 0 with SCK
   ≤ clk/8 (e.g. ≤ 6 MHz at 50 MHz). Bit-banging works fine.
3. Assemble a program: `python tools/bmasm.py examples/uart_tx.s -o uart_tx.hex --list`.
4. Load it. Send `0x04 0x00` (halt). For each word *i*, send `0x01 i hi lo`. Write any
   parameters with `0x02 reg value`. Then send `0x04 0x03` (reset PC and run).
5. Exchange data through the registers as the program header describes (read with `0x03 reg 0x00`).

Example: UART transmit at 115200 baud with a 50 MHz clock (`examples/uart_tx.s`, TX on `uo[0]`).

1. Before running, write r10 = 0x01 and r11 = 0xB0 (434 − 2 cycles per bit).
2. To send a byte, wait until r0 reads 0, then write the byte to r1 and write 1 to r0.

The other examples:

- `uart_rx.s`: RX on `ui[0]`.
- `spi_master.s`: SCK `uo[1]`, MOSI `uo[2]`, CS_N `uo[3]`, MISO `ui[1]`.
- `i2c_master.s`: SCL `uio[0]`, SDA `uio[1]`. Needs pull-ups.

Simple smoke test without any protocol hardware:

1. Load `PIN 0, T` / `WAIT 4095` / `JMP 0`.
2. Run it. `uo[0]` toggles every 4097 cycles, giving a ~6.1 kHz square wave at 50 MHz.

## External hardware

- A host that can do SPI mode 0 on four pins: the TT demo board's RP2040 or any microcontroller.
- For I2C: pull-up resistors (e.g. 4.7 kΩ) on `uio[0]` (SCL) and `uio[1]` (SDA), plus an I2C device to talk to.
- Optional: a USB–UART adapter on `uo[0]`/`ui[0]`, or any SPI or I2C peripheral, to try the example programs.
