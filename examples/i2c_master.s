; I2C master: open-drain on uio pins, with clock-stretching support.
;
; Pins:     SCL = pin 8 (uio[0]), SDA = pin 9 (uio[1]). Both are open drain (driven low or released);
;           the board must have pull-ups.
; Mailbox:  r0  (host) command; the program clears r0 when the command is done:
;             1  START (also a repeated START)
;             2  STOP
;             3  WRITE byte r1            -> r2 = the slave's ack bit (0 = ACK, 1 = NACK)
;             4  READ byte                -> r2 = the byte; r1 bit 0 = what we send in the ack slot
;                                            (0 = ACK, 1 = NACK for the last byte of a read)
; Timing:   Q = quarter bit time in cycles. Default Q=35 at 50 MHz gives ~340 kHz and meets the
;           I2C Fast-mode minimums (UM10204 Table 10): tLOW >= 2Q+2 cycles (1.44 us >= 1.3),
;           tHIGH >= 2Q (1.4 us >= 0.6), tSU;STA = tHD;STA = tSU;STO = 2Q, tBUF = 4Q,
;           tSU;DAT = Q+1. Every SCL release is followed by WAITPIN SCL,1, so a slave that
;           stretches the clock just delays the high phase. For Standard mode use Q >= 125.
.equ SCL, 8
.equ SDA, 9
.equ Q, 35

        PIN   SCL, Z
        PIN   SDA, Z
main:   CMPI  r0, 0
        JZ    main
        CMPI  r0, 1
        JZ    start
        CMPI  r0, 2
        JZ    stop
        CMPI  r0, 3
        JZ    write
        CMPI  r0, 4
        JZ    read
done:   LDI   r0, 0
        JMP   main

start:  PIN   SDA, Z            ; for a repeated START SCL is low here, so this is legal
        WAIT  Q
        PIN   SCL, Z
        WAITPIN SCL, 1
        WAIT  2*Q               ; tSU;STA
        PIN   SDA, 0            ; START: SDA falls while SCL is high
        WAIT  2*Q               ; tHD;STA
        PIN   SCL, 0
        WAIT  Q
        JMP   done

stop:   PIN   SDA, 0            ; SCL is low
        WAIT  Q
        PIN   SCL, Z
        WAITPIN SCL, 1
        WAIT  2*Q               ; tSU;STO
        PIN   SDA, Z            ; STOP: SDA rises while SCL is high
        WAIT  4*Q               ; tBUF before any new START
        JMP   done

write:  MOV   r4, r1
        LDI   r3, 8
wbit:   SHOUT r4, SDA, MSB, OD  ; SCL low: put the bit on SDA (1 = release)
        WAIT  Q                 ; tSU;DAT
        PIN   SCL, Z
        WAITPIN SCL, 1          ; waits out clock stretching
        WAIT  2*Q
        PIN   SCL, 0
        WAIT  Q
        DJNZ  r3, wbit
        PIN   SDA, Z            ; let the slave drive the ack bit
        LDI   r2, 0
        WAIT  Q
        PIN   SCL, Z
        WAITPIN SCL, 1
        WAIT  Q
        SHIN  r2, SDA, MSB      ; r2 = 0 ACK / 1 NACK
        WAIT  Q
        PIN   SCL, 0
        WAIT  Q
        JMP   done

read:   PIN   SDA, Z
        LDI   r3, 8
rbit:   WAIT  Q
        PIN   SCL, Z
        WAITPIN SCL, 1
        WAIT  Q
        SHIN  r2, SDA, MSB      ; sample in the middle of SCL high
        WAIT  Q
        PIN   SCL, 0
        WAIT  Q
        DJNZ  r3, rbit
        MOV   r4, r1
        SHOUT r4, SDA, LSB, OD  ; ack slot: r1 bit 0 (0 = ACK drives low, 1 = NACK releases)
        WAIT  Q
        PIN   SCL, Z
        WAITPIN SCL, 1
        WAIT  2*Q
        PIN   SCL, 0
        WAIT  Q
        PIN   SDA, Z
        JMP   done
