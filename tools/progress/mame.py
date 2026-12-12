# SPDX-License-Identifier: GPL-3.0-or-later
"""MAME oracle coverage catalog and live measurement against an xspe source tree.

Scans src/isa/, src/dev/, and active machines under src/sys/ (both 1-level src/sys/<board>/ and
2-level src/sys/<family>/<board>/ with a machine.cmake and non-skeleton Lisp code) against a
curated catalog of classic CPUs/DSPs/MCUs, shared peripheral chips, and iconic board families
tracked with MAME hardware behaviour as the oracle (xspe issue #1740).
"""

import os

# (id, aliases-tuple, short-label) — neutral technical labels (no game titles or console-maker prose)
CPUS = (
    ('z80', ('z80',), 'Zilog Z80'),
    ('m6502', ('m6502',), 'MOS 6502 / 6510 / 6507'),
    ('m68k', ('m68k',), 'Motorola 68000 / 680x0'),
    ('m6809', ('m6809',), 'Motorola MC6809 / MC6809E'),
    ('m6800', ('m6800',), 'Motorola MC6800 / MC6801 / MC6803'),
    ('mcs48', ('mcs48',), 'Intel MCS-48 (8035/8039/8048/8049)'),
    ('mcs51', ('mcs51',), 'Intel MCS-51 (8031/8051/8052)'),
    ('spc700', ('spc700',), 'SPC700 8-bit audio CPU'),
    ('w65c816', ('w65c816', 'm65816', '65816'), 'WDC 65C816 (16-bit)'),
    ('i8080', ('i8080', 'i8085'), 'Intel 8080 / 8085 (exact P/N flags)'),
    ('tms9900', ('tms9900',), 'TI TMS9900 (16-bit workspace)'),
    ('s2650', ('s2650',), 'Signetics 2650'),
    ('cdp1802', ('cdp1802',), 'RCA COSMAC CDP1802'),
    ('f8', ('f8',), 'Fairchild F8 / 3850'),
    ('cp1610', ('cp1610',), 'GI CP1610'),
    ('scmp', ('scmp',), 'National SC/MP'),
    ('hd6309', ('hd6309',), 'Hitachi HD6309 / K052001'),
    ('m68hc11', ('m68hc11',), 'Motorola 68HC11'),
    ('v30', ('v30', 'v20', 'v30mz'), 'NEC V20 / V30 / V33 / V30MZ'),
    ('v60', ('v60', 'v70'), 'NEC V60 / V70'),
    ('v810', ('v810',), 'NEC V810'),
    ('x86', ('x86',), 'Intel x86 (8086 to x86-64)'),
    ('mips', ('mips',), 'MIPS I-IV / R3000A / R4300 / R5900'),
    ('sh', ('sh',), 'Hitachi SuperH (SH-2 / SH-4)'),
    ('a32', ('a32',), 'ARM7 / ARM9 / ARM11'),
    ('ppc', ('ppc',), 'PowerPC / Cell PPU / Gekko'),
    ('gbsm83', ('gbsm83',), 'Sharp SM83'),
    ('h8300', ('h8300',), 'Hitachi H8/300'),
    ('tlcs90', ('tlcs90', 'tlcs900'), 'Toshiba TLCS-90 / TLCS-900'),
    ('upd7810', ('upd7810',), 'NEC uPD7810 / uPD7807'),
    ('i960', ('i960',), 'Intel i960 RISC'),
    ('tms34010', ('tms34010', 'tms34020'), 'TI TMS34010 / TMS34020 GSP'),
    ('tms32010', ('tms32010', 'tms320c31'), 'TI TMS32010 / TMS320C31 DSP'),
    ('adsp2100', ('adsp2100',), 'Analog Devices ADSP-21xx DSP'),
    ('dsp56k', ('dsp56k',), 'Motorola DSP56001'),
    ('tms1000', ('tms1000', 'sm510', 'cop400'), '4-bit MCUs (TMS1000 / SM510 / COP400)'),
)

DEVS = (
    ('tms9918', ('tms9918',), 'TI TMS9918A / TMS9928A VDP'),
    ('ay8910', ('ay8910',), 'GI AY-3-8910 / YM2149 PSG'),
    ('sn76489', ('sn76489',), 'TI SN76489 / SN76496 DCSG'),
    ('i8255', ('i8255',), 'Intel 8255A PPI'),
    ('i8254', ('i8254', 'i8253'), 'Intel 8253 / 8254 PIT'),
    ('mc6845', ('mc6845',), 'Motorola MC6845 CRTC'),
    ('ym2151', ('ym2151',), 'Yamaha YM2151 OPM'),
    ('msm6295', ('msm6295',), 'OKI MSM6295 ADPCM'),
    ('m6522', ('m6522',), 'MOS 6522 VIA'),
    ('m6821', ('m6821',), 'Motorola MC6821 PIA'),
    ('pokey', ('pokey',), 'Atari POKEY'),
    ('ym2610', ('ym2610',), 'Yamaha YM2610 OPNB'),
    ('tiasound', ('tiasound',), 'Atari TIA audio'),
    ('namcowsg', ('namcowsg',), 'Namco 3-ch wavetable PSG'),
    ('sid', ('sid',), 'MOS 6581 / 8580 SID'),
    ('ym2203', ('ym2203',), 'Yamaha YM2203 OPN'),
    ('ym2413', ('ym2413',), 'Yamaha YM2413 OPLL'),
    ('tms5220', ('tms5220',), 'TI TMS5220 LPC speech'),
    ('ym2608', ('ym2608',), 'Yamaha YM2608 OPNA'),
    ('ym3812', ('ym3812', 'ymf262'), 'Yamaha YM3812 OPL2 / OPL3'),
    ('k052109', ('k052109',), 'Konami K052109 / K051960 video'),
    ('k051649', ('k051649', 'k053260', 'k054539'), 'Konami SCC / PCM audio'),
    ('z80ctc', ('z80ctc', 'z80pio', 'z80sio'), 'Zilog Z80-CTC / PIO / SIO'),
    ('mc68901', ('mc68901',), 'Motorola MC68901 MFP'),
    ('saa1099', ('saa1099',), 'Philips SAA1099 stereo PSG'),
    ('qsound', ('qsound',), 'QSound 16-ch DSP'),
    ('segapcm', ('segapcm', 'rf5c68'), 'Multi-channel PCM (SegaPCM / RF5C68)'),
    ('upd7220', ('upd7220',), 'NEC uPD7220 GDC'),
    ('upd765', ('upd765', 'wd177x'), 'NEC uPD765 / WD177x FDC'),
    ('voodoo', ('voodoo',), '3dfx Voodoo SST-1 / Voodoo2'),
)

BOARDS = (
    ('msx1', ('msx1',), 'MSX1'),
    ('msx2', ('msx2',), 'MSX2 / MSX2+'),
    ('coleco', ('coleco',), 'ColecoVision'),
    ('zxspec', ('zxspec',), 'ZX Spectrum'),
    ('midway8080', ('midway8080',), 'Midway 8080 arcade'),
    ('sg1000', ('sg1000',), 'SG-1000'),
    ('sms', ('sms',), 'Master System / Game Gear'),
    ('cpc', ('cpc',), 'Amstrad CPC 464/6128'),
    ('apple2', ('apple2',), 'Apple II / II+'),
    ('bbcmicro', ('bbcmicro',), 'BBC Micro Model B'),
    ('cps1', ('cps1',), 'CPS-1 arcade'),
    ('cps2', ('cps2',), 'CPS-2 arcade'),
    ('cps3', ('cps3',), 'CPS-3 arcade'),
    ('williams', ('williams',), 'Williams 6809 arcade'),
    ('vectrex', ('vectrex',), 'GCE Vectrex'),
    ('atari800', ('atari800',), 'Atari 800'),
    ('coco', ('coco',), 'TRS-80 Color Computer'),
    ('mc10', ('mc10',), 'TRS-80 MC-10'),
    ('dkong', ('dkong',), 'TKG4 Z80 + MCS-48 arcade'),
    ('odyssey2', ('odyssey2',), 'Odyssey 2 / Videopac'),
    ('taitof2', ('taitof2',), 'Taito F2 arcade'),
    ('galaxian', ('galaxian',), 'Galaxian-class Z80 arcade'),
    ('pacman', ('pacman',), 'Namco Z80 arcade'),
    ('segas16', ('segas16',), 'System 16B arcade'),
    ('ti99', ('ti99',), 'TI-99/4A'),
    ('arcadia', ('arcadia',), 'Arcadia 2001'),
    ('toaplan1', ('toaplan1',), 'Toaplan 1 arcade'),
    ('m72', ('m72',), 'Irem M72 arcade'),
    ('neogeo', ('neogeo',), 'Neo Geo MVS / AES'),
    ('a2600', ('a2600',), 'Atari 2600'),
    ('a5200', ('a5200',), 'Atari 5200'),
    ('a7800', ('a7800',), 'Atari 7800'),
    ('c64', ('c64',), 'Commodore 64'),
    ('amiga', ('amiga',), 'Amiga'),
    ('st', ('st',), 'Atari ST'),
    ('pce', ('pce',), 'PC Engine / TurboGrafx-16'),
    ('pcfx', ('pcfx',), 'PC-FX'),
    ('towns', ('towns',), 'FM Towns'),
    ('snes', ('snes',), '16-bit 65C816 + SPC700 console'),
    ('konami6809', ('konami6809', 'konami_6809', 'konamigx'), 'Konami 6809 / GX arcade'),
    ('atari_vec', ('atari_vec', 'atarivec'), 'Atari DVG / AVG vector arcade'),
    ('x68000', ('x68000',), 'Sharp X68000'),
    ('pc98', ('pc98',), 'NEC PC-9801 / PC-9821'),
    ('midway_y', ('midway_y', 'midwayy'), 'Midway Y / T / Wolf / X-Unit'),
    ('naomi', ('naomi', 'stv'), 'NAOMI / ST-V arcade'),
    ('seattle', ('seattle', 'vegas'), 'Midway Seattle / Vegas (Voodoo)'),
    ('model1', ('model1', 'model2', 'model3'), 'Model 1 / 2 / 3 3D arcade'),
    ('namcos2', ('namcos2', 'namcos11', 'namcos12', 'namcos22'), 'Namco System 2 / 11 / 12 / 22'),
    ('cave', ('cave',), 'CAVE 68000 / CV1000 arcade'),
    ('intellivision', ('intellivision',), 'Intellivision'),
    ('channelf', ('channelf',), 'Fairchild Channel F'),
    ('wswan', ('wswan',), 'WonderSwan / Color'),
    ('ngp', ('ngp',), 'Neo Geo Pocket / Color'),
)


def _active_machines(tree):
    """active (non-skeleton) machine names in src/sys/, supporting both 1-level and 2-level layouts"""
    out = set()
    sys_root = os.path.join(tree.root, 'src', 'sys')
    if not os.path.isdir(sys_root):
        return out
    for first in tree.dirs('src/sys'):
        rel1 = 'src/sys/' + first
        if tree.exists(rel1 + '/machine.cmake'):
            if tree.files(rel1):
                out.add(first)
            continue
        for second in tree.dirs(rel1):
            rel2 = rel1 + '/' + second
            if tree.exists(rel2 + '/machine.cmake') and tree.files(rel2):
                out.add(first + '/' + second)
                out.add(second)
    return out


def _scan_group(catalog, present):
    items = []
    done = 0
    for cid, aliases, label in catalog:
        ok = any(a in present for a in aliases)
        if ok:
            done += 1
        items.append({'id': cid, 'label': label, 'done': ok})
    return items, [done, len(catalog)]


def measure(tree):
    """measure live MAME oracle coverage directly from an xspe source tree"""
    isas = set(tree.dirs('src/isa'))
    devs = set(tree.dirs('src/dev')) | (isas & {'voodoo'})
    boards = _active_machines(tree)
    cpu_items, cpu_tot = _scan_group(CPUS, isas)
    dev_items, dev_tot = _scan_group(DEVS, devs)
    board_items, board_tot = _scan_group(BOARDS, boards)
    all_done = cpu_tot[0] + dev_tot[0] + board_tot[0]
    all_tot = cpu_tot[1] + dev_tot[1] + board_tot[1]
    return {
        'cpus': cpu_items,
        'devs': dev_items,
        'boards': board_items,
        'totals': {
            'cpus': cpu_tot,
            'devs': dev_tot,
            'boards': board_tot,
            'all': [all_done, all_tot],
        },
    }


def panels(mame_data):
    """render.svg()-compatible panels for mame.svg"""
    def tiles(items, kind):
        out = []
        for it in items:
            state = 'in tree' if it['done'] else 'todo'
            out.append({
                'label': it['id'],
                'done': 1 if it['done'] else 0,
                'total': 1,
                'title': '%s (%s): %s - %s' % (it['id'], kind, it['label'], state),
            })
        return out

    return [{
        'title': 'MAME oracle coverage',
        'note': 'measured automatically from xspe src/isa, src/dev and active src/sys machines (issue #1740)',
        'sections': [
            {'title': 'Classic CPUs / DSPs / MCUs (src/isa)', 'tiles': tiles(mame_data['cpus'], 'ISA'),
             'layout': 'grid', 'tile': (111, 26), 'what': 'ISA'},
            {'title': 'Shared peripheral chips (src/dev)', 'tiles': tiles(mame_data['devs'], 'chip'),
             'layout': 'grid', 'tile': (111, 26), 'what': 'chip'},
            {'title': 'Iconic board families (src/sys)', 'tiles': tiles(mame_data['boards'], 'board'),
             'layout': 'grid', 'tile': (111, 26), 'what': 'board'},
        ],
    }]
