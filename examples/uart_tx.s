; UART transmitter: 8N1, LSB first, baud set at runtime.
;
; Pins:     TX = output pin 0 (uo[0]); idles high.
; Mailbox:  r10:r11  (host, before RUN)  BIT-2, where BIT = clock cycles per bit
;                    (434 = 115200 baud at 50 MHz -> r10=0x01, r11=0xB0)
;           r1       (host)  byte to send
;           r0       (host sets 1 = send; the program clears it as soon as it has copied r1,
;                     so the host can queue the next byte while this one is on the wire)
; Timing:   start and data bits are exactly BIT cycles each; the stop bit is BIT+4 cycles
;           (UART allows any stop length >= 1 bit). BIT >= 3.
.equ TX, 0

        PIN   TX, 1             ; idle = mark
idle:   CMPI  r0, 0
        JZ    idle
        MOV   r2, r1
        LDI   r0, 0             ; byte taken
        PIN   TX, 0             ; start bit                      cycle t
        WAITR r10, r11          ;                                 t+1 .. t+BIT-2
        LDI   r3, 8             ;                                 t+BIT-1
bit:    SHOUT r2, TX, LSB       ; data bit (every BIT cycles)     t+BIT, t+2BIT, ...
        WAITR r10, r11
        DJNZ  r3, bit
        PIN   TX, 1             ; stop bit                        t+9BIT
        WAITR r10, r11
        JMP   idle              ; next start bit >= BIT+4 cycles later
