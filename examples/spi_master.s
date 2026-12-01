; SPI master: mode 0 (CPOL=0, CPHA=0), MSB first, 8-bit transfers, full duplex.
;
; Pins:     SCK = out 1, MOSI = out 2, CS_N = out 3, MISO = in 1
; Mailbox:  r1  (host)     byte to send
;           r0  (host)     1 = transfer one byte and keep CS_N low,
;                          2 = transfer one byte and then raise CS_N (last byte of a transaction)
;                          The program clears r0 when the byte is done.
;           r2  (program)  byte received during the last transfer
; Timing:   SCK period = 2*HALF cycles exactly (high HALF, low HALF). Default HALF=5: 5 MHz at 50 MHz.
;           HALF >= 4, so MISO (which the slave changes on the falling edge) has passed the input
;           synchroniser by the time it is sampled, one cycle after SCK rises.
;           MOSI changes 2 cycles after SCK falls. CS_N falls HALF+1 cycles before the first SCK rise
;           and rises HALF+5 cycles after the last SCK fall.
.equ SCK, 1
.equ MOSI, 2
.equ CS, 3
.equ MISO, 1
.equ HALF, 5

        PIN   CS, 1
        PIN   SCK, 0
idle:   CMPI  r0, 0
        JZ    idle
        PIN   CS, 0             ; no-op if already low (multi-byte transaction)
        MOV   r4, r1
        LDI   r3, 8
bit:    SHOUT r4, MOSI, MSB     ; SCK low: present the next bit
        WAIT  HALF-3
        PIN   SCK, 1            ; slave samples MOSI on this rising edge
        SHIN  r5, MISO, MSB     ; ... and so do we (MISO)
        WAIT  HALF-2
        PIN   SCK, 0            ; slave shifts out its next MISO bit
        DJNZ  r3, bit
        MOV   r2, r5
        CMPI  r0, 2
        JNZ   fin
        WAIT  HALF
        PIN   CS, 1
fin:    LDI   r0, 0
        JMP   idle
