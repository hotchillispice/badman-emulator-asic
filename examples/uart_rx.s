; UART receiver: 8N1, LSB first, baud set at runtime, samples each bit in its middle.
;
; Pins:     RX = input pin 0 (ui[0]).
; Mailbox:  r10:r11  (host, before RUN)  BIT-2       (BIT = clock cycles per bit)
;           r12:r13  (host, before RUN)  BIT/2 - 3   (integer division; BIT >= 8)
;           r1       (program)  received byte
;           r0       (program sets 1 when r1 holds a new byte; the host clears it to 0)
;           r4       (program)  framing-error count (stop bit was 0; the byte is dropped and the
;                               receiver waits for the line to go idle (high) again)
;           r5       (program)  overrun count (a byte arrived while r0 was still 1; r1 is overwritten)
; Timing:   WAITPIN sees the start edge through the same 2-flop synchroniser that SHIN uses, so the
;           synchroniser delay cancels out: the start bit is re-checked in its middle (a shorter
;           low glitch is ignored), data bit k is sampled 1.5+k bit times after the edge, the stop
;           bit at 9.5 bit times (-1 cycle). The program is back at WAITPIN well before the stop
;           bit ends.
.equ RX, 0

start:  LDI   r6, 0
        LDI   r7, 1
        WAITPIN RX, 0           ; start edge seen                cycle d
        WAITR r12, r13          ;                                 d+1 .. d+BIT/2-3
        SHIN  r6, RX, MSB       ; middle of the start bit         d+BIT/2-2
        TST   r6, r7
        JNZ   start             ; line high again: glitch, not a start bit
        LDI   r3, 8
bit:    WAITR r10, r11
        SHIN  r2, RX, LSB       ; bit k sampled at d + BIT/2 + (k+1)*BIT
        DJNZ  r3, bit
        WAITR r10, r11
        SHIN  r6, RX, MSB       ; r6 = {0..., start=0, stop}: bit 0 is the stop bit
        TST   r6, r7
        JZ    ferr
        CMPI  r0, 0
        JZ    store
        ADDI  r5, 1             ; overrun: the previous byte was never collected
store:  MOV   r1, r2
        LDI   r0, 1
        JMP   start
ferr:   ADDI  r4, 1
        WAITPIN RX, 1           ; wait for idle before hunting for the next start bit
        JMP   start
