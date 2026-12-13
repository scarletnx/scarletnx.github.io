# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto-discovers shared hardware devices under src/dev/ (supporting both 1-level src/dev/<chip>/
and 2-level src/dev/<category>/<chip>/) aligned with xspe's official src/dev/ categories."""

import os
import re

CATEGORIES = (
    ('audio', 'Audio'),
    ('video', 'Video'),
    ('gpu', 'GPUs'),
    ('storage', 'Storage'),
    ('timer', 'Timers'),
    ('irq', 'IRQ'),
    ('io', 'I/O'),
    ('usb', 'USB'),
    ('input', 'Input'),
    ('net', 'Net / Wireless'),
    ('bus', 'Bus'),
    ('soc', 'SoC'),
    ('mem', 'Memory'),
    ('crypto', 'Crypto'),
    ('coproc', 'Coprocessors'),
    ('misc', 'Misc'),
)

_CAT_ORDER = [k for k, _ in CATEGORIES]
_CAT_LABELS = dict(CATEGORIES)

_KNOWN_CAT = {
    # audio
    'ay8910': 'audio', 'gus': 'audio', 'msm6295': 'audio', 'namcowsg': 'audio', 'opl': 'audio',
    'pokey': 'audio', 'psg': 'audio', 'sb16': 'audio', 'sid': 'audio', 'sn76489': 'audio',
    'spu': 'audio', 'spu2': 'audio', 'tiasound': 'audio', 'tms5220': 'audio',
    'ym2151': 'audio', 'ym2203': 'audio', 'ym2413': 'audio', 'ym2608': 'audio', 'ym2610': 'audio',
    # video
    'fb': 'video', 'mc6845': 'video', 'tms9918': 'video', 'vga': 'video', 'v9938': 'video',
    # storage
    'ahci': 'storage', 'ata': 'storage', 'blk': 'storage', 'nvme': 'storage',
    'pflash': 'storage', 'sdcard': 'storage', 'sdhci': 'storage', 'upd765': 'storage', 'wd177x': 'storage',
    # timer
    'acpipm': 'timer', 'hpet': 'timer', 'i8254': 'timer', 'rcnt': 'timer', 'rtc': 'timer', 'z80ctc': 'timer',
    # irq
    'gic': 'irq', 'i8259': 'irq', 'ioapic': 'irq', 'lapic': 'irq',
    # io
    'gpio': 'io', 'i2c': 'io', 'i8255': 'io', 'm6522': 'io', 'm6821': 'io',
    'mc68901': 'io', 'serial': 'io', 'spi': 'io', 'uart': 'io',
    # usb
    'ehci': 'usb', 'ohci': 'usb', 'xhci': 'usb',
    # input
    'ps2': 'input',
    # net
    'bt': 'net',
    # bus
    'dev': 'bus', 'isa': 'bus', 'pci': 'bus',
    # soc
    'tegra': 'soc',
    # misc
    'fwcfg': 'misc',
}


def _summary_line(tree, rel):
    """first meaningful description line from README.md or main .lisp file"""
    d = os.path.join(tree.root, rel)
    cands = ['README.md'] + sorted(f for f in os.listdir(d) if f.endswith('.lisp') and f != 'package.lisp')
    for fn in cands:
        p = os.path.join(d, fn)
        if not os.path.isfile(p):
            continue
        for line in tree.text(rel + '/' + fn).splitlines()[:15]:
            s = line.strip()
            if not s or 'SPDX' in s or s.startswith(('<!--', '(in-package', '(defpackage')):
                continue
            s = re.sub(r'^[;#\s]+', '', s).strip()
            if ' - ' in s:
                s = s.split(' - ', 1)[1].strip()
            if s:
                return s[:120]
    return ''


def _infer_category(chip_id, parent_cat, desc):
    if parent_cat:
        return parent_cat.lower()
    if chip_id in _KNOWN_CAT:
        return _KNOWN_CAT[chip_id]
    low = (chip_id + ' ' + desc).lower()
    if any(w in low for w in ('sound', 'audio', 'synth', 'psg', 'adpcm', 'speech', 'fm ', 'voices', 'opl')):
        return 'audio'
    if any(w in low for w in ('dgpu', 'igpu', 'gpu ')):
        return 'gpu'
    if any(w in low for w in ('video', 'vdp', 'crtc', 'vga', 'scanout', 'display', 'pixel', 'framebuffer')):
        return 'video'
    if any(w in low for w in ('sata', 'ata ', 'nvme', 'block ', 'flash', 'sd ', 'sdhc', 'floppy', 'fdc', 'disk')):
        return 'storage'
    if any(w in low for w in ('interrupt', 'apic', 'gic', 'pic')):
        return 'irq'
    if any(w in low for w in ('timer', 'counter', 'clock', 'rtc', 'pit', 'acpi')):
        return 'timer'
    if any(w in low for w in ('usb', 'xhci', 'ehci', 'ohci', 'uhci')):
        return 'usb'
    if any(w in low for w in ('keyboard', 'mouse', 'ps/2', 'gamepad', 'joystick', 'hid')):
        return 'input'
    if any(w in low for w in ('ethernet', 'nic', 'wifi', 'wlan', 'bluetooth', 'network')):
        return 'net'
    if any(w in low for w in ('crypto', 'aes', 'sha', 'tsec', 'cipher', 'trng')):
        return 'crypto'
    if any(w in low for w in ('coproc', 'accel')):
        return 'coproc'
    if any(w in low for w in ('dram', 'sdram', 'ddr', 'memory controller', 'mmu')):
        return 'mem'
    if any(w in low for w in ('soc', 'tegra', 'apb dma')):
        return 'soc'
    if any(w in low for w in ('uart', 'serial', 'gpio', 'i2c', 'spi', 'ppi', 'via', 'pia')):
        return 'io'
    if any(w in low for w in ('bus', 'pci', 'isa', 'dma')):
        return 'bus'
    return 'misc'


def discover(tree):
    """discover all shared devices in src/dev/ (both 1-level src/dev/<chip>/ and 2-level src/dev/<cat>/<chip>/)"""
    dev_root = os.path.join(tree.root, 'src', 'dev')
    if not os.path.isdir(dev_root):
        return []
    found = []
    for first in tree.dirs('src/dev'):
        rel1 = 'src/dev/' + first
        has_lisp = any(f.endswith('.lisp') for f in os.listdir(os.path.join(tree.root, rel1)))
        has_cmake = tree.exists(rel1 + '/files.cmake')
        if has_lisp or has_cmake:
            found.append((first, None, rel1))
        else:
            for second in tree.dirs(rel1):
                rel2 = rel1 + '/' + second
                if tree.exists(rel2 + '/files.cmake') or any(
                        f.endswith('.lisp') for f in os.listdir(os.path.join(tree.root, rel2))):
                    found.append((second, first, rel2))
    out = []
    for chip_id, parent_cat, rel in sorted(found, key=lambda x: x[0]):
        desc = _summary_line(tree, rel)
        cat = _infer_category(chip_id, parent_cat, desc)
        lisp_files = tree.files(rel)
        area_key = rel[4:]  # dev/<chip> or dev/<cat>/<chip>
        out.append({
            'id': chip_id,
            'path': rel,
            'area': area_key,
            'category': cat,
            'files': len(lisp_files),
            'desc': desc,
            'used_by': [],
        })
    return out


def category_label(cat):
    return _CAT_LABELS.get(cat, cat)


def measure(tree, machines_data=None):
    """measure shared devices grouped by official src/dev/ category, cross-linked with src/sys machines"""
    devs = discover(tree)
    by_cat = {}
    if machines_data:
        for d in devs:
            used = []
            for mname, mv in sorted(machines_data.items()):
                areas = mv.get('areas', ())
                if d['area'] in areas or ('dev/' + d['id']) in areas:
                    used.append(mname)
            d['used_by'] = used
    for d in devs:
        by_cat.setdefault(d['category'], []).append(d)
    # Order by official CATEGORIES first, then any newly added 2-level categories alphabetically
    ordered_cats = [k for k in _CAT_ORDER if k in by_cat] + sorted(k for k in by_cat if k not in _CAT_LABELS)
    counts = {k: len(by_cat[k]) for k in ordered_cats}
    return {
        'items': devs,
        'categories': ordered_cats,
        'by_category': by_cat,
        'counts': counts,
        'total': len(devs),
    }
