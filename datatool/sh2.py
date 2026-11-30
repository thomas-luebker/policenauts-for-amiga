#!/usr/bin/env python3
"""A small SH-2 interpreter: enough to run Konami's hand-written routines (picture decoders) on
the Mac, so our own decoders can be checked against the original bit for bit.

Big-endian memory as a dict of regions; delay slots; the instructions those routines use. An
unknown opcode raises -- extend it then. Not a Saturn emulator: no peripherals, no interrupts.

    cpu = SH2()
    cpu.map(0x06034540, open('work/d1/PROG/DISPLAY.BIN','rb').read())
    cpu.map(0x06100000, data)                 # input
    cpu.map(0x06200000, bytes(0x10000))       # output
    cpu.call(0x0604A0A4, r4=0x06200000, r5=0x06100000, r6=288)
"""
import struct

RET = 0xDEAD0000                      # return address that ends call()


class SH2:
    def __init__(self):
        self.regions = []                 # (base, bytearray)
        self.r = [0] * 16
        self.pc = 0
        self.pr = 0
        self.t = 0
        self.q = self.m = 0
        self.macl = self.mach = 0
        self.gbr = 0
        self.steps = 0
        self.map(0x0FFF0000, bytes(0x10000))          # a stack

    # ---- memory ---------------------------------------------------------------------------
    def map(self, base, data):
        self.regions.append((base, bytearray(data)))

    def _find(self, a, n):
        for base, mem in self.regions:
            if base <= a and a + n <= base + len(mem):
                return mem, a - base
        raise MemoryError(f'unmapped {a:08x} (pc {self.pc:08x})')

    def rd(self, a, n):
        a &= 0xFFFFFFFF
        mem, o = self._find(a, n)
        return int.from_bytes(mem[o:o + n], 'big')

    def wr(self, a, n, v):
        a &= 0xFFFFFFFF
        mem, o = self._find(a, n)
        mem[o:o + n] = (v & ((1 << (8 * n)) - 1)).to_bytes(n, 'big')

    def read(self, a, n):
        mem, o = self._find(a, n)
        return bytes(mem[o:o + n])

    # ---- execution ------------------------------------------------------------------------
    def call(self, addr, maxsteps=50_000_000, **regs):
        for k, v in regs.items():
            self.r[int(k[1:])] = v & 0xFFFFFFFF
        self.r[15] = 0x0FFFFF00
        self.pr = RET
        self.pc = addr
        while self.pc != RET:
            self.step()
            if self.steps > maxsteps:
                raise RuntimeError('step limit')
        return self.r[0]

    def step(self, delay=False):
        pc = self.pc
        op = self.rd(pc, 2)
        self.steps += 1
        nxt = pc + 2
        R = self.r
        n = (op >> 8) & 15
        m = (op >> 4) & 15
        i8 = op & 0xFF
        s8 = i8 - 256 if i8 & 0x80 else i8
        hi = op >> 12
        jump = None          # (target, delayed)

        def s32(v):
            v &= 0xFFFFFFFF
            return v - (1 << 32) if v & 0x80000000 else v

        if op == 0x0009:                                   # nop
            pass
        elif op == 0x0008: self.t = 0                      # clrt
        elif op == 0x0018: self.t = 1                      # sett
        elif op == 0x0028: self.macl = self.mach = 0       # clrmac
        elif op == 0x0019: self.q = self.m = self.t = 0    # div0u
        elif op & 0xF00F == 0x2007:                        # div0s Rm,Rn
            self.q = (R[n] >> 31) & 1; self.m = (R[m] >> 31) & 1; self.t = self.q ^ self.m
        elif op & 0xF00F == 0x3004:                        # div1 Rm,Rn (as in the SH-2 manual)
            old_q = self.q
            self.q = (R[n] >> 31) & 1
            R[n] = ((R[n] << 1) | self.t) & 0xFFFFFFFF
            tmp0 = R[n]
            if old_q == self.m:                            # subtract
                R[n] = (R[n] - (R[m] & 0xFFFFFFFF)) & 0xFFFFFFFF
                tmp1 = int(R[n] > tmp0)
            else:                                          # add
                R[n] = (R[n] + (R[m] & 0xFFFFFFFF)) & 0xFFFFFFFF
                tmp1 = int(R[n] < tmp0)
            if old_q == 0:
                if self.m == 0: self.q = tmp1 if self.q == 0 else int(tmp1 == 0)
                else:           self.q = int(tmp1 == 0) if self.q == 0 else tmp1
            else:
                if self.m == 0: self.q = tmp1 if self.q == 0 else int(tmp1 == 0)
                else:           self.q = int(tmp1 == 0) if self.q == 0 else tmp1
            self.t = int(self.q == self.m)
        elif op & 0xF00F == 0x300E:                        # addc
            s = (R[n] & 0xFFFFFFFF) + (R[m] & 0xFFFFFFFF) + self.t
            R[n] = s; self.t = s >> 32
        elif op & 0xF00F == 0x300A:                        # subc
            s = (R[n] & 0xFFFFFFFF) - (R[m] & 0xFFFFFFFF) - self.t
            R[n] = s; self.t = int(s < 0)
        elif op & 0xF00F == 0x600A:                        # negc
            s = -(R[m] & 0xFFFFFFFF) - self.t
            R[n] = s; self.t = int(s < 0)
        elif op & 0xF00F == 0x3005:                        # dmulu.l
            p = (R[n] & 0xFFFFFFFF) * (R[m] & 0xFFFFFFFF)
            self.macl = p & 0xFFFFFFFF; self.mach = (p >> 32) & 0xFFFFFFFF
        elif op & 0xF00F == 0x300D:                        # dmuls.l
            p = s32(R[n]) * s32(R[m])
            self.macl = p & 0xFFFFFFFF; self.mach = (p >> 32) & 0xFFFFFFFF
        elif op & 0xF00F == 0x200C:                        # cmp/str
            x = (R[n] ^ R[m]) & 0xFFFFFFFF
            self.t = int(any(((x >> s) & 0xFF) == 0 for s in (0, 8, 16, 24)))
        elif op & 0xF0FF == 0x401A: self.macl = R[n] & 0xFFFFFFFF     # lds macl
        elif op & 0xF0FF == 0x400A: self.mach = R[n] & 0xFFFFFFFF     # lds mach
        elif op & 0xF0FF == 0x4016: self.macl = self.rd(R[n], 4); R[n] += 4   # lds.l @Rn+,macl
        elif op & 0xF0FF == 0x4012: R[n] -= 4; self.wr(R[n], 4, self.macl)    # sts.l macl,@-Rn
        elif op == 0x000B:                                 # rts
            jump = (self.pr, True)
        elif op & 0xF00F == 0x600C: R[n] = R[m] & 0xFF                      # extu.b
        elif op & 0xF00F == 0x600D: R[n] = R[m] & 0xFFFF                    # extu.w
        elif op & 0xF00F == 0x600E: R[n] = (R[m] & 0xFF) - (0x100 if R[m] & 0x80 else 0)   # exts.b
        elif op & 0xF00F == 0x600F: R[n] = (R[m] & 0xFFFF) - (0x10000 if R[m] & 0x8000 else 0)  # exts.w
        elif op & 0xF00F == 0x6003: R[n] = R[m]                             # mov
        elif op & 0xF00F == 0x6000: v = self.rd(R[m], 1); R[n] = v - 0x100 if v & 0x80 else v      # mov.b @Rm
        elif op & 0xF00F == 0x6001: v = self.rd(R[m], 2); R[n] = v - 0x10000 if v & 0x8000 else v  # mov.w @Rm
        elif op & 0xF00F == 0x6002: R[n] = self.rd(R[m], 4)                 # mov.l @Rm
        elif op & 0xF00F == 0x6004:                                          # mov.b @Rm+
            v = self.rd(R[m], 1); R[n] = v - 0x100 if v & 0x80 else v
            if n != m: R[m] += 1
        elif op & 0xF00F == 0x6005:
            v = self.rd(R[m], 2); R[n] = v - 0x10000 if v & 0x8000 else v
            if n != m: R[m] += 2
        elif op & 0xF00F == 0x6006:
            R[n] = self.rd(R[m], 4)
            if n != m: R[m] += 4
        elif op & 0xF00F == 0x6007: R[n] = ~R[m]                            # not
        elif op & 0xF00F == 0x6008: R[n] = ((R[m] & 0xFFFF) << 16) | ((R[m] >> 16) & 0xFFFF) if False else ((R[m] & 0xFFFF0000) | ((R[m] & 0xFF) << 8) | ((R[m] >> 8) & 0xFF))  # swap.b
        elif op & 0xF00F == 0x6009: R[n] = ((R[m] << 16) | ((R[m] >> 16) & 0xFFFF))   # swap.w
        elif op & 0xF00F == 0x600B: R[n] = -R[m]                            # neg
        elif op & 0xF00F == 0x2000: self.wr(R[n], 1, R[m])                  # mov.b Rm,@Rn
        elif op & 0xF00F == 0x2001: self.wr(R[n], 2, R[m])
        elif op & 0xF00F == 0x2002: self.wr(R[n], 4, R[m])
        elif op & 0xF00F == 0x2004: R[n] -= 1; self.wr(R[n], 1, R[m])
        elif op & 0xF00F == 0x2005: R[n] -= 2; self.wr(R[n], 2, R[m])
        elif op & 0xF00F == 0x2006: R[n] -= 4; self.wr(R[n], 4, R[m])
        elif op & 0xF00F == 0x2008: self.t = int((R[n] & R[m] & 0xFFFFFFFF) == 0)   # tst
        elif op & 0xF00F == 0x2009: R[n] &= R[m]
        elif op & 0xF00F == 0x200A: R[n] ^= R[m]
        elif op & 0xF00F == 0x200B: R[n] |= R[m]
        elif op & 0xF00F == 0x200D: R[n] = ((R[n] >> 16) & 0xFFFF) | ((R[m] & 0xFFFF) << 16)   # xtrct
        elif op & 0xF00F == 0x3000: self.t = int((R[n] & 0xFFFFFFFF) == (R[m] & 0xFFFFFFFF))  # cmp/eq
        elif op & 0xF00F == 0x3002: self.t = int((R[n] & 0xFFFFFFFF) >= (R[m] & 0xFFFFFFFF))  # cmp/hs
        elif op & 0xF00F == 0x3003: self.t = int(s32(R[n]) >= s32(R[m]))                     # cmp/ge
        elif op & 0xF00F == 0x3006: self.t = int((R[n] & 0xFFFFFFFF) > (R[m] & 0xFFFFFFFF))   # cmp/hi
        elif op & 0xF00F == 0x3007: self.t = int(s32(R[n]) > s32(R[m]))                      # cmp/gt
        elif op & 0xF00F == 0x3008: R[n] -= R[m]
        elif op & 0xF00F == 0x300C: R[n] += R[m]
        elif op & 0xF00F == 0x0007: self.macl = (s32(R[n]) * s32(R[m])) & 0xFFFFFFFF          # mul.l
        elif op & 0xF00F == 0x200F: self.macl = (((R[n] & 0xFFFF) - (0x10000 if R[n] & 0x8000 else 0)) * ((R[m] & 0xFFFF) - (0x10000 if R[m] & 0x8000 else 0))) & 0xFFFFFFFF  # muls.w
        elif op & 0xF00F == 0x200E: self.macl = ((R[n] & 0xFFFF) * (R[m] & 0xFFFF)) & 0xFFFFFFFF   # mulu.w
        elif op & 0xF00F == 0x0004: self.wr(R[n] + R[0], 1, R[m])           # mov.b Rm,@(r0,Rn)
        elif op & 0xF00F == 0x0005: self.wr(R[n] + R[0], 2, R[m])
        elif op & 0xF00F == 0x0006: self.wr(R[n] + R[0], 4, R[m])
        elif op & 0xF00F == 0x000C: v = self.rd(R[m] + R[0], 1); R[n] = v - 0x100 if v & 0x80 else v
        elif op & 0xF00F == 0x000D: v = self.rd(R[m] + R[0], 2); R[n] = v - 0x10000 if v & 0x8000 else v
        elif op & 0xF00F == 0x000E: R[n] = self.rd(R[m] + R[0], 4)
        elif op & 0xF0FF == 0x001A: R[n] = self.macl                       # sts macl
        elif op & 0xF0FF == 0x000A: R[n] = self.mach
        elif op & 0xF0FF == 0x002A: R[n] = self.pr                         # sts pr
        elif op & 0xF0FF == 0x0029: R[n] = self.t                          # movt
        elif op & 0xF0FF == 0x4000: self.t = (R[n] >> 31) & 1; R[n] <<= 1                # shll
        elif op & 0xF0FF == 0x4001: self.t = R[n] & 1; R[n] = (R[n] & 0xFFFFFFFF) >> 1    # shlr
        elif op & 0xF0FF == 0x4020: self.t = (R[n] >> 31) & 1; R[n] <<= 1                 # shal
        elif op & 0xF0FF == 0x4021: self.t = R[n] & 1; R[n] = s32(R[n]) >> 1             # shar
        elif op & 0xF0FF == 0x4008: R[n] <<= 2
        elif op & 0xF0FF == 0x4009: R[n] = (R[n] & 0xFFFFFFFF) >> 2
        elif op & 0xF0FF == 0x4018: R[n] <<= 8
        elif op & 0xF0FF == 0x4019: R[n] = (R[n] & 0xFFFFFFFF) >> 8
        elif op & 0xF0FF == 0x4028: R[n] <<= 16
        elif op & 0xF0FF == 0x4029: R[n] = (R[n] & 0xFFFFFFFF) >> 16
        elif op & 0xF0FF == 0x4004: c = (R[n] >> 31) & 1; R[n] = (R[n] << 1) | c; self.t = c         # rotl
        elif op & 0xF0FF == 0x4005: c = R[n] & 1; R[n] = ((R[n] & 0xFFFFFFFF) >> 1) | (c << 31); self.t = c  # rotr
        elif op & 0xF0FF == 0x4010: R[n] -= 1; self.t = int((R[n] & 0xFFFFFFFF) == 0)    # dt
        elif op & 0xF0FF == 0x4011: self.t = int(s32(R[n]) >= 0)                          # cmp/pz
        elif op & 0xF0FF == 0x4015: self.t = int(s32(R[n]) > 0)                           # cmp/pl
        elif op & 0xF0FF == 0x4022: R[n] -= 4; self.wr(R[n], 4, self.pr)                 # sts.l pr,@-Rn
        elif op & 0xF0FF == 0x4026: self.pr = self.rd(R[n], 4); R[n] += 4                # lds.l @Rm+,pr
        elif op & 0xF0FF == 0x402A: self.pr = R[n]                                        # lds pr
        elif op & 0xF0FF == 0x401E: self.gbr = R[n]
        elif op & 0xF0FF == 0x402B: jump = (R[n], True)                                   # jmp @Rn
        elif op & 0xF0FF == 0x400B: self.pr = pc + 4; jump = (R[n], True)                # jsr @Rn
        elif op & 0xF0FF == 0x0023: jump = (pc + 4 + R[n], True)                          # braf
        elif op & 0xF0FF == 0x0003: self.pr = pc + 4; jump = (pc + 4 + R[n], True)        # bsrf
        elif hi == 0x7: R[n] += s8                                                        # add #imm
        elif hi == 0xE: R[n] = s8                                                         # mov #imm
        elif hi == 0x9: R[n] = self.rd(pc + 4 + i8 * 2, 2); R[n] -= 0x10000 if R[n] & 0x8000 else 0   # mov.w @(disp,pc)
        elif hi == 0xD: R[n] = self.rd(((pc + 4) & ~3) + i8 * 4, 4)                        # mov.l @(disp,pc)
        elif op >> 8 == 0xC7: R[0] = ((pc + 4) & ~3) + i8 * 4                              # mova
        elif op >> 8 == 0xC9: R[0] &= i8
        elif op >> 8 == 0xCB: R[0] |= i8
        elif op >> 8 == 0xCA: R[0] ^= i8
        elif op >> 8 == 0xC8: self.t = int((R[0] & i8) == 0)                               # tst #imm
        elif op >> 8 == 0x88: self.t = int((R[0] & 0xFFFFFFFF) == (s8 & 0xFFFFFFFF))     # cmp/eq #imm
        elif op >> 8 == 0x89: jump = (pc + 4 + s8 * 2, False) if self.t else None          # bt
        elif op >> 8 == 0x8B: jump = (pc + 4 + s8 * 2, False) if not self.t else None      # bf
        elif op >> 8 == 0x8D: jump = (pc + 4 + s8 * 2, True) if self.t else None           # bt/s
        elif op >> 8 == 0x8F: jump = (pc + 4 + s8 * 2, True) if not self.t else None       # bf/s
        elif op >> 8 == 0x84: v = self.rd(R[m] + (op & 15), 1); R[0] = v - 0x100 if v & 0x80 else v     # mov.b @(d,Rm),r0
        elif op >> 8 == 0x85: v = self.rd(R[m] + (op & 15) * 2, 2); R[0] = v - 0x10000 if v & 0x8000 else v
        elif op >> 8 == 0x80: self.wr(R[m] + (op & 15), 1, R[0])                         # mov.b r0,@(d,Rn)
        elif op >> 8 == 0x81: self.wr(R[m] + (op & 15) * 2, 2, R[0])
        elif hi == 0x5: R[n] = self.rd(R[m] + (op & 15) * 4, 4)                            # mov.l @(d,Rm)
        elif hi == 0x1: self.wr(R[n] + (op & 15) * 4, 4, R[m])                             # mov.l Rm,@(d,Rn)
        elif hi == 0xA or hi == 0xB:                                                       # bra / bsr
            d = op & 0xFFF
            d = d - 0x1000 if d & 0x800 else d
            if hi == 0xB: self.pr = pc + 4
            jump = (pc + 4 + d * 2, True)
        else:
            raise NotImplementedError(f'SH-2 opcode {op:04x} at {pc:08x}')

        for k in range(16):
            R[k] &= 0xFFFFFFFF
        if delay:
            if jump: raise RuntimeError('branch in a delay slot')
            self.pc = nxt
            return
        if jump is None:
            self.pc = nxt
        elif not jump[1]:
            self.pc = jump[0] & 0xFFFFFFFF
        else:
            self.pc = nxt
            self.step(delay=True)
            self.pc = jump[0] & 0xFFFFFFFF
