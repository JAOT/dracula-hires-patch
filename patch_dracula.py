#!/usr/bin/env python3
"""Dracula (1997, ComputerHouse) - high resolution battle view patcher.

Usage: python patch_dracula.py Dracula.exe Dracula_hires.exe WIDTH HEIGHT
WIDTH-160 and HEIGHT must be multiples of 40 (e.g. 1920 1080, 3440 1440).
"""
import sys, struct

try:
    import capstone
except ImportError:
    capstone = None

IMAGE_BASE = 0x400000
TEXT_VA, TEXT_RAW = 0x401000, 0x400


class Patcher:
    def __init__(self, data, W, H):
        self.d = bytearray(data)
        self.W, self.H = W, H
        self.VX = (W - 160) // 40
        self.VY = H // 40
        self.log = []
        self._init_sections()
        self.cave_va = None

    # ---------- PE helpers ----------
    def _init_sections(self):
        d = self.d
        self.pe = struct.unpack_from('<I', d, 0x3c)[0]
        self.nsec = struct.unpack_from('<H', d, self.pe + 6)[0]
        self.opt = self.pe + 24
        self.sect_tab = self.opt + struct.unpack_from('<H', d, self.pe + 20)[0]
        self.secs = []
        for i in range(self.nsec):
            o = self.sect_tab + 40 * i
            name = bytes(d[o:o + 8]).rstrip(b'\0')
            vs, va, rs, rp = struct.unpack_from('<4I', d, o + 8)
            self.secs.append((name, va, vs, rs, rp))

    def off(self, va):
        rva = va - IMAGE_BASE
        for name, sva, vs, rs, rp in self.secs:
            if sva <= rva < sva + max(vs, rs):
                if rva - sva >= rs:
                    raise ValueError('VA %x not backed by file' % va)
                return rp + rva - sva
        raise ValueError('VA %x outside sections' % va)

    def add_section(self, name, size):
        d = self.d
        falign = struct.unpack_from('<I', d, self.opt + 36)[0]
        salign = struct.unpack_from('<I', d, self.opt + 32)[0]
        last = self.secs[-1]
        va = (last[1] + max(last[2], last[3]) + salign - 1) // salign * salign
        raw = (len(d) + falign - 1) // falign * falign
        rsize = (size + falign - 1) // falign * falign
        o = self.sect_tab + 40 * self.nsec
        if o + 40 > struct.unpack_from('<I', d, self.opt + 60)[0]:
            raise RuntimeError('no room for section header')
        d.extend(b'\0' * (raw - len(d)))
        d.extend(b'\xcc' * rsize)
        hdr = name.ljust(8, b'\0') + struct.pack('<4I', size, va, rsize, raw) + b'\0' * 12 + \
            struct.pack('<I', 0xE0000020)  # code|exec|read|write
        d[o:o + 40] = hdr
        self.nsec += 1
        struct.pack_into('<H', d, self.pe + 6, self.nsec)
        simg = (va + size + salign - 1) // salign * salign
        struct.pack_into('<I', d, self.opt + 56, simg)
        self._init_sections()
        self.cave_va = IMAGE_BASE + va
        self.cave_end = self.cave_va + size
        return self.cave_va

    # ---------- patch primitives ----------
    def check(self, va, expect_hex):
        o = self.off(va)
        exp = bytes.fromhex(expect_hex.replace(' ', ''))
        got = bytes(self.d[o:o + len(exp)])
        if got != exp:
            raise RuntimeError('mismatch at %x: expected %s got %s' % (va, exp.hex(), got.hex()))
        return o

    def write(self, va, data):
        o = self.off(va)
        self.d[o:o + len(data)] = data

    def imm(self, va, expect_hex, new, old=None):
        """Replace the (last) immediate/displacement of the instruction at va.
        expect_hex is the full instruction encoding; the immediate is located by
        searching the trailing bytes for the old value."""
        o = self.check(va, expect_hex)
        ins = bytes.fromhex(expect_hex.replace(' ', ''))
        # locate value: try imm32 at end, then imm8 at end, then disp32 / disp8
        cands = []
        if old is not None:
            for size, fmt in ((4, '<i'), (1, '<b')):
                for pos in range(len(ins) - size, 0, -1):
                    if struct.unpack_from(fmt, ins, pos)[0] == old:
                        cands.append((pos, size, fmt))
                        break
                if cands:
                    break
        else:
            raise ValueError('old value required')
        if not cands:
            raise RuntimeError('old value %d not in instruction at %x' % (old, va))
        pos, size, fmt = cands[0]
        if size == 1 and not -128 <= new <= 127:
            raise RuntimeError('value %d does not fit imm8 at %x' % (new, va))
        struct.pack_into(fmt, self.d, o + pos, new)
        self.log.append('%08x: %d -> %d' % (va, old, new))

    def cave(self, code):
        va = self.cave_ptr
        self.write(va, code)
        self.cave_ptr += (len(code) + 15) // 16 * 16
        assert self.cave_ptr <= self.cave_end
        return va

    def call_to(self, va, expect_hex, cave_code):
        """Replace instruction(s) at va (len(expect) bytes >= 5) with a call to a
        cave that executes cave_code then returns."""
        self.check(va, expect_hex)
        n = len(bytes.fromhex(expect_hex.replace(' ', '')))
        assert n >= 5
        target = self.cave(cave_code + b'\xc3')
        rel = target - (va + 5)
        self.write(va, b'\xe8' + struct.pack('<i', rel) + b'\x90' * (n - 5))
        self.log.append('%08x: call cave %08x' % (va, target))


MODESWITCH_CODE = (
    'a1a89c5e006083f80374378b1d08507a008b0d0c507a0083f802750c8b1d00507a008b0d04507a00391d18a55e007508390d1ca55e00740a5153e80500000083c40861c35589e581ec8000000060a15ca75e0085c07410508b08ff5108c7055ca75e0000000000a154a75e0085c07410508b08ff5108c70554a75e0000000000a150a75e0085c07410508b08ff5108c70550a75e00000000008b4508a318a55e00a3b0b746008b450ca31ca55e00a3b4b74600a12ca75e00ff3540a75e00ff750cff7508508b08ff51548d7d8031c0b91b000000f3abc745806c000000c7458421000000c7459401000000c745e818020000a12ca75e006a006850a75e008d558052508b08ff511885c0754bc745f804000000a150a75e006854a75e008d55f852508b08ff5130a150a75e00ff3504a75e00508b08ff517cff750cff7508b830b54100ffd083c408a35ca75e00c7059c214900010000006189ec5dc3')


FRAME_CODE = (  # assembled at 0x7a5170
    'e89bfeffff83f8027571813d1ca55e00e00100007e658b0d54a75e0085c9745b6083ec748d7c2410b91900000031c0f3abc744241064000000c7042400000000c7442404e0010000c7442408a0000000a11ca55e008944240ca154a75e008d4c24105168000400016a006a008d54241052508b08ff511483c47461c3')
PAUSEKEY_CODE = (  # assembled at 0x7a51f0
    '83fd130f841982c7ff83fd780f841082c7ff83fd7a0f840782c7ffe9d482c7ff')


# Little x86 encoders for cave code ---------------------------------------
REG = {'eax': 0, 'ecx': 1, 'edx': 2, 'ebx': 3, 'esp': 4, 'ebp': 5, 'esi': 6, 'edi': 7}

def mov_r_imm(r, v):
    return bytes([0xb8 + REG[r]]) + struct.pack('<i', v)

def mov_r_mem_disp32(dst, base, disp):
    return bytes([0x8b, 0x80 | (REG[dst] << 3) | REG[base]]) + struct.pack('<i', disp)


def apply(p):
    W, H, VX, VY = p.W, p.H, p.VX, p.VY
    MX, MY = 128 - VX, 128 - VY          # max scroll in tiles
    I = p.imm

    # --- screen mode switching -------------------------------------------
    # The game starts in 640x480 as before. A hook in the main state
    # dispatcher switches the DirectDraw mode to WxH while the battle state
    # (2) is active and back to 640x480 for menus, strategic map and videos.
    p.check(0x46b7a8, '00000000 00000000 80020000 e0010000')
    assert p.cave_va == 0x7a5000, hex(p.cave_va)
    p.write(0x7a5000, struct.pack('<4i', W, H, 640, 480))
    p.write(0x7a5010, bytes.fromhex(MODESWITCH_CODE))
    # FRAME_CODE (at 0x7a5170) calls the mode switch, then in battle clears the
    # strip below the 480 px tall left panel so the mouse cursor leaves no trails.
    p.write(0x7a5170, bytes.fromhex(FRAME_CODE))
    p.check(0x415e86, 'a1a89c5e00')
    p.write(0x415e86, b'\xe8' + struct.pack('<i', 0x7a5170 - (0x415e86 + 5)))
    p.log.append('00415e86: state dispatcher -> mode switch / frame hook')

    # F9 and F11 pause the battle too (for keyboards without Pause/Break).
    p.write(0x7a51f0, bytes.fromhex(PAUSEKEY_CODE))
    p.check(0x41d409, '83fd13 0f85d2000000')
    p.write(0x41d409, b'\xe9' + struct.pack('<i', 0x7a51f0 - (0x41d409 + 5)) + b'\x90' * 4)
    p.log.append('0041d409: pause key also F9 / F11')
    p.cave_ptr = 0x7a5240

    # pause screen (state 3, battle only): centre the 120x50 "Pause" sprite
    I(0x415f15, '68d7000000', H // 2 - 25, 215)
    I(0x415f1a, '6840010000', W // 2 - 60, 320)

    # --- scroll clamps (tile units) ------------------------------------
    for a, e, axis in [
        (0x44c360, '83f874', 'x'), (0x44c365, 'b874000000', 'x'),
        (0x44c372, '83fa74', 'y'), (0x44c377, 'ba74000000', 'y'),
        (0x44c398, '83f874', 'x'), (0x44c39d, 'c781587a050074000000', 'x'),
        (0x44c3c2, '83fa74', 'y'), (0x44c3cf, 'c7805c7a050074000000', 'y'),
        (0x44db01, '83f874', 'x'), (0x44db06, 'c781587a050074000000', 'x'),
        (0x44db22, '83f874', 'y'), (0x44db27, 'c7815c7a050074000000', 'y'),
        (0x44dc4a, '83f874', 'x'), (0x44dc4f, 'c781587a050074000000', 'x'),
        (0x44dc6b, '83f874', 'y'), (0x44dc70, 'c7815c7a050074000000', 'y'),
        (0x44eada, '83f874', 'x'), (0x44eadf, 'c783587a050074000000', 'x'),
        (0x44eb01, '83f874', 'y'), (0x44eb06, 'c7835c7a050074000000', 'y'),
        (0x45108d, '83f874', 'x'), (0x451092, 'c781587a050074000000', 'x'),
        (0x4510ae, '83f874', 'y'), (0x4510b3, 'c7815c7a050074000000', 'y'),
        (0x452aef, 'b874000000', 'x'), (0x452be9, 'b874000000', 'y'),
        (0x44890c, '837dfc74', 'x'), (0x448912, 'c745fc74000000', 'x'),
        (0x448928, '837df874', 'y'), (0x44892e, 'c745f874000000', 'y'),
        (0x448a05, '837dfc74', 'x'), (0x448a0b, 'c745fc74000000', 'x'),
        (0x448a21, '837df874', 'y'), (0x448a27, 'c745f874000000', 'y'),
    ]:
        I(a, e, MX if axis == 'x' else MY, 116)

    # shared-register clamps: register holds MX for the X test; reload it
    # with MY right before the Y test via a small cave.
    for regload_va, base, reg, ld_va, ld_hex in [
        (0x44fdd0, 'edi', 'ecx', 0x44fde9, '8b875c7a0500'),
        (0x44fedb, 'esi', 'ecx', 0x44fefc, '8b865c7a0500'),
        (0x451ec3, 'ebx', 'ecx', 0x451edc, '8b835c7a0500'),
        (0x45319b, 'esi', 'ecx', 0x4531bc, '8b865c7a0500'),
        (0x44ba87, 'ecx', 'edx', 0x44baae, '8b815c7a0500'),
    ]:
        I(regload_va, bytes([0xb8 + REG[reg]]).hex() + '74000000', MX, 116)
        p.call_to(ld_va, ld_hex, mov_r_mem_disp32('eax', base, 0x57a5c) + mov_r_imm(reg, MY))
    # 4520a0: edge-scroll test; edx=116 compared with x then y scroll
    I(0x4520cc, 'ba74000000', MX, 116)
    p.call_to(0x4520f5, '8b35ccfc5800',  # mov esi,[mouse_y]; always runs before the y tests
              bytes.fromhex('8b35ccfc5800') + mov_r_imm('edx', MY))

    # --- view centring (half view, tiles) -------------------------------
    for a, axis in [(0x4488dc, 'x'), (0x4488f7, 'y'), (0x4489d5, 'x'), (0x4489f0, 'y'),
                    (0x44ba56, 'x'), (0x44ba84, 'y'), (0x44daab, 'x'), (0x44dae6, 'y'),
                    (0x44dbf4, 'x'), (0x44dc2f, 'y')]:
        I(a, '83e806', VX // 2 if axis == 'x' else VY // 2, 6)
    # minimap click -> centre: mouse - (15 + half view)
    I(0x44c352, '83c2eb', -(15 + VY // 2), -0x15)
    I(0x44c355, '8d41eb', -(15 + VX // 2), -0x15)

    # --- minimap view rectangle (tiles + 17) ----------------------------
    for a, e, axis in [(0x44fe1f, '83c21d', 'y'), (0x44fe22, '8d481d', 'x'),
                       (0x44fe4d, '83c21d', 'x'), (0x44fe50, '8d481d', 'y'),
                       (0x44fe7e, '8d481d', 'x'), (0x44feac, '8d481d', 'y')]:
        I(a, e, 17 + (VX if axis == 'x' else VY), 0x1d)

    # --- terrain / fog drawing loops -------------------------------------
    WX, HY = W - 40, H - 40     # 600 / 440
    for a, e, v in [
        (0x44ffac, '81fbb8010000', 'h'), (0x44ffc8, '3d58020000', 'w'),
        (0x452047, '81f9b8010000', 'h'), (0x452067, '3d58020000', 'w'),
        (0x452d9c, '05b8010000', 'h'), (0x452dc0, '81fd58020000', 'w'),
        (0x452ede, '0558020000', 'w'), (0x452ef1, '81fdb8010000', 'h'),
        (0x453029, '0558020000', 'w'), (0x4530c2, '05b8010000', 'h'),
        (0x45316c, '81c6b8010000', 'h'), (0x453173, '0558020000', 'w'),
        (0x4533a0, '8d88b8010000', 'h'), (0x45352d, '3d58020000', 'w'),
        (0x45370f, '8d8858020000', 'w'), (0x45389e, '3db8010000', 'h'),
        (0x453ab4, '8da858020000', 'w'), (0x453c6f, '8da8b8010000', 'h'),
        (0x453e26, '81c1b8010000', 'h'), (0x453e52, '8da858020000', 'w'),
        (0x4540cb, '0558020000', 'w'), (0x4540de, '81c1b8010000', 'h'),
        (0x41177b, 'bb58020000', 'w'), (0x411793, 'bbb8010000', 'h'),
        (0x41186e, 'bb58020000', 'w'), (0x411886, 'bbb8010000', 'h'),
    ]:
        I(a, e, WX if v == 'w' else HY, 600 if v == 'w' else 440)
    # last column / row index (+11)
    for a, e, axis in [
        (0x452d45, '83c10b', 'y'), (0x452e73, '83c00b', 'x'), (0x452fb2, '83c00b', 'x'),
        (0x453057, '83c10b', 'y'), (0x4530f2, '83c00b', 'x'), (0x4530f5, '83c10b', 'y'),
        (0x4533b8, '83c50b', 'y'), (0x453715, '83c50b', 'x'), (0x453aa3, '83c70b', 'x'),
        (0x453c67, '83c30b', 'y'), (0x453e3f, '83c70b', 'x'), (0x453e4a, '83c30b', 'y'),
    ]:
        I(a, e, (VX if axis == 'x' else VY) - 1, 11)
    # buildings visibility (+12)
    I(0x41153a, '8d5e0c', VX, 12)
    I(0x411556, '8d5d0c', VY, 12)
    # left panel copy height
    I(0x45410b, 'c7442424e0010000', H, 480)

    # --- clipping against the right / bottom screen edge ----------------
    R, B = W - 1, H - 1
    for a, e in [(0x41176f, '81fb7f020000'), (0x411862, '81fb7f020000'),
                 (0x44be34, '3d7f020000'), (0x44beff, 'b87f020000'), (0x44c2f2, 'b87f020000'),
                 (0x44c455, 'b87f020000'), (0x44c867, 'b87f020000'), (0x44ca70, 'b87f020000'),
                 (0x44cd70, 'b87f020000'), (0x44cf24, 'b87f020000'), (0x44d1a2, '3d7f020000'),
                 (0x44d1a9, 'c74424247f020000'),
                 (0x4520e1, '81f97f020000'), (0x45274c, '81fd7f020000'), (0x4527c1, '81fd7f020000'),
                 (0x452886, '81fd7f020000'), (0x4529aa, '81fd7f020000'),
                 (0x4553c1, '81fa7f020000'), (0x45550a, '81fe7f020000'), (0x455550, '3d7f020000'),
                 (0x455557, 'b87f020000'), (0x4555d1, '81fe7f020000'), (0x4555d9, 'be7f020000'),
                 (0x4555ec, '3d7f020000'), (0x4555f3, 'b87f020000'), (0x4557c3, '81f97f020000'),
                 (0x4557cb, 'b87f020000'), (0x455c73, '81fe7f020000'),
                 (0x455e69, '81fd7f020000'), (0x455eec, '3d7f020000'), (0x456305, '81fa7f020000'),
                 (0x456432, '3d7f020000'), (0x456533, '81f97f020000')]:
        I(a, e, R, 639)
    for a, e in [(0x41178b, '81fbdf010000'), (0x41187e, '81fbdf010000'),
                 (0x44be4c, '3ddf010000'), (0x44bf07, 'b8df010000'), (0x44c2fa, 'b8df010000'),
                 (0x44c45d, 'b8df010000'), (0x44c86f, 'b8df010000'), (0x44ca78, 'b8df010000'),
                 (0x44cd78, 'b8df010000'), (0x44cf2c, 'b8df010000'), (0x44d1bd, '81fbdf010000'),
                 (0x44d1c5, 'bbdf010000'),
                 (0x45210d, '81fedf010000'), (0x45275e, '81fddf010000'), (0x4527d3, '81fddf010000'),
                 (0x45289a, '81fddf010000'), (0x4529bc, '81fddf010000'),
                 (0x4553df, '81fadf010000'), (0x455534, '81fbdf010000'), (0x455581, '81f9df010000'),
                 (0x455589, 'b9df010000'), (0x455604, '81fbdf010000'), (0x45560c, 'bbdf010000'),
                 (0x455619, '81f9df010000'), (0x455621, 'b9df010000'), (0x455c89, '81fedf010000'),
                 (0x455e7e, '81f9df010000'), (0x455f07, '3ddf010000'), (0x456321, '81fadf010000'),
                 (0x45644d, '3ddf010000'), (0x45654f, '3ddf010000')]:
        I(a, e, B, 479)
    for a, e, old, new in [
        (0x4553c9, 'ba80020000', 640, W), (0x4553e7, 'bae0010000', 480, H),
        (0x455c7b, 'be80020000', 640, W), (0x455c91, 'bee0010000', 480, H),
        (0x455dc4, '81fd7b020000', 635, W - 5), (0x455dd8, '81f9db010000', 475, H - 5),
        (0x455e26, '81fd78020000', 632, W - 8), (0x455e3a, '81f9d9010000', 473, H - 7),
        (0x455ef7, 'ba72020000', 626, W - 14), (0x455f12, 'bad2010000', 466, H - 14),
        (0x456311, 'b860020000', 608, W - 32), (0x45632d, 'b8c0010000', 448, H - 32),
        (0x45643d, 'b840020000', 576, W - 64), (0x456458, 'b8a0010000', 416, H - 64),
        (0x45653f, 'ba40020000', 576, W - 64), (0x45655a, 'b9a0010000', 416, H - 64),
        (0x452545, 'be60020000', 608, W - 32), (0x452576, 'be60020000', 608, W - 32),
        (0x45257b, 'bfc0010000', 448, H - 32), (0x4525a3, 'bfc0010000', 448, H - 32),
        # selection rectangle clipping (sub 0x450000)
        (0x45005d, '81fe7e020000', 638, W - 2), (0x450067, 'be7e020000', 638, W - 2),
        (0x45007a, '81fdde010000', 478, H - 2), (0x450086, 'bdde010000', 478, H - 2),
        (0x45009e, '81fb7e020000', 638, W - 2), (0x4500aa, 'bb7e020000', 638, W - 2),
        (0x4500bb, '81ffde010000', 478, H - 2), (0x4500c7, 'bfde010000', 478, H - 2),
        # mouse clamp / SetCursorPos while dragging (0x44de93..)
        (0x44deb4, '3d7e020000', 638, W - 2), (0x44dec0, 'c705c8fc58007e020000', 638, W - 2),
        (0x44decb, '687e020000', 638, W - 2),
        (0x44df6f, '81f9de010000', 478, H - 2), (0x44df77, '68de010000', 478, H - 2),
        (0x44df7d, 'c705ccfc5800de010000', 478, H - 2),
    ]:
        I(a, e, new, old)


def main():
    if len(sys.argv) != 5:
        print(__doc__); sys.exit(1)
    src, dst, W, H = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    if (W - 160) % 40 or H % 40 or W < 640 or H < 480:
        w2 = max(640, 160 + round((W - 160) / 40) * 40)
        h2 = max(480, round(H / 40) * 40)
        sys.exit('Resolucao invalida: LARGURA-160 e ALTURA tem de ser multiplos de 40 '
                 '(minimo 640x480). Experimenta %dx%d.' % (w2, h2))
    data = open(src, 'rb').read()
    p = Patcher(data, W, H)
    try:
        p.add_section(b'.hires', 0x1000)
        apply(p)
    except (RuntimeError, AssertionError) as e:
        if isinstance(e, AssertionError) or 'mismatch' in str(e) or 'section' in str(e):
            sys.exit('Este ficheiro nao e o Dracula.exe original (ou ja tem o patch). '
                     'Usa o executavel original. (%s)' % e)
        sys.exit('Resolucao demasiado grande para o jogo (%s).' % e)
    open(dst, 'wb').write(p.d)
    print('patched %d locations -> %s (%dx%d, view %dx%d tiles)' % (len(p.log), dst, W, H, p.VX, p.VY))


if __name__ == '__main__':
    main()
