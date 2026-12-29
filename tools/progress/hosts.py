# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto-discovers xspe's host targets separately from guest ISAs across four layers:
  1. src/isel/         CPU & GPU host tile layers (define-isel-host, *vec.lisp, grv*.lisp)
  2. src/rec/          Native recompiler emitters (emit*.lisp, gen*.lisp, <guest><host>.lisp)
  3. tools/ctil/resolute/ + src/hostisa/  Host OS & runtime platforms (unix, win32, android, dos)
  4. src/present/ + src/files.cmake       Host GPU presenters (XSPE_GPU)
Everything is read live from the xspe tree."""

import os
import re

import sexp

_REC_PAIR = re.compile(r'^([a-z0-9]+?)(x86|a64|i386|ppc|rv64)(?:m)?\.lisp$')
_REC_PAIR_STEM = re.compile(r'^([a-z0-9]+?)(x86|a64|i386|ppc|rv64)$')
_REC_CORE_PREFIX = {'emit', 'gen', 'space', 'vec', 'aot', 'flag'}
_OS_PLATFORMS = ('unix', 'win32', 'android', 'dos')
_RESOLUTE_SKIP = {'common'}


def _cpuhost_entries(tree, isa_dirs):
    """discover CPU hosts declared by src/isa/*/cpuhost.cmake -> [(host_name, rec_family)].
    Honours XSPE_CPU_HOST_NAMES (e.g. src/isa/arm/cpuhost.cmake declaring a64) and
    XSPE_CPU_HOST_REC_FAMILY_<host> when present."""
    entries = []
    seen = set()
    for d in sorted(isa_dirs):
        rel = 'src/%s/cpuhost.cmake' % isa_dirs[d]
        if not tree.exists(rel):
            continue
        txt = tree.text(rel)
        m_names = re.search(r'(?m)^\s*set\s*\(\s*XSPE_CPU_HOST_NAMES\s+([^)]+)\)', txt)
        names = m_names.group(1).split() if m_names else [d]
        for h in names:
            if h in seen:
                continue
            seen.add(h)
            m_fam = re.search(r'(?m)^\s*set\s*\(\s*XSPE_CPU_HOST_REC_FAMILY_%s\s+([^\s)]+)' % re.escape(h), txt)
            fam = m_fam.group(1).strip('"') if m_fam else h
            entries.append((h, fam))
    return entries


def rec_pairs_by_host(tree):
    """discover {host: set(guests)} live from legacy src/rec/ pairs, zero-file auto pairs
    (cmake/pairplans.cmake, cmake/recpairs.cmake, src/isel/<g><h>.lisp) and tools/cbcaot/."""
    rec_dir = os.path.join(tree.root, 'src', 'rec')
    if not os.path.isdir(rec_dir):
        return {}
    rec_files = set(os.listdir(rec_dir))
    pairs_by_host = {}

    def add_pair(guest, host):
        if guest and host and guest not in _REC_CORE_PREFIX:
            pairs_by_host.setdefault(host, set()).add(guest)

    # 1. Legacy src/rec/<guest><host>[m].lisp files (also keeps history.py accurate on older commits)
    for fn in sorted(rec_files):
        m = _REC_PAIR.match(fn)
        if m:
            add_pair(m.group(1), m.group(2))

    # 2. Zero-file auto pairs in cmake/pairplans.cmake (XSPE_AUTO_PAIR_<guest><host>)
    if tree.exists('cmake/pairplans.cmake'):
        pp = tree.text('cmake/pairplans.cmake')
        for m in re.finditer(r'\bset\s*\(\s*XSPE_AUTO_PAIR_([a-z0-9]+)\b', pp):
            pm = _REC_PAIR_STEM.match(m.group(1))
            if pm:
                add_pair(pm.group(1), pm.group(2))

    # 3. Declarative recompiler pairs in cmake/recpairs.cmake
    if tree.exists('cmake/recpairs.cmake'):
        rp = tree.text('cmake/recpairs.cmake')
        for m in re.finditer(r'\bset\s*\(\s*XSPE_REC_(?:PAIR|PAIR_MODELS|AUTO_REGMAP)_([a-z0-9]+)\b', rp):
            pm = _REC_PAIR_STEM.match(m.group(1))
            if pm:
                add_pair(pm.group(1), pm.group(2))
        for m in re.finditer(r'\bset\s*\(\s*XSPE_REC_MACHINE_REGMAP_([a-z0-9]+)\s+"([a-z0-9]+)\b', rp):
            pm = _REC_PAIR_STEM.match(m.group(1))
            if pm:
                add_pair(m.group(2), pm.group(2))

        # 3b. Automatic (guest, host) pair derivation via xspe_rec_auto_guests + XSPE_REC_NO_HOST_<guest>
        if 'xspe_rec_auto_guests' in rp:
            auto_guests = set()
            for mf in tree.files('src/sys', ['*/machine.cmake', '*/*/machine.cmake']):
                for m in re.finditer(r'(?m)^\s*set\s*\(\s*XSPE_MACHINE_REC\s+([^)]+)\)', tree.text(mf)):
                    for g in m.group(1).split():
                        if g and not g.startswith('$'):
                            auto_guests.add(g)
            for fn in sorted(rec_files):
                if fn.endswith('.lisp'):
                    rg = fn[:-5]
                    if rg not in _REC_CORE_PREFIX and (
                            tree.exists('src/isa/%s/package.lisp' % rg)
                            or tree.exists('src/isa/arm/%s/package.lisp' % rg)):
                        auto_guests.add(rg)
            no_host = {}
            for m in re.finditer(r'(?m)^\s*set\s*\(\s*XSPE_REC_NO_HOST_([a-z0-9]+)\s+([^)]+)\)', rp):
                no_host[m.group(1)] = set(m.group(2).split())
            host_entries = list(_cpuhost_entries(tree, tree.sources.isas))
            if tree.exists('src/isel/i386.lisp') and not any(h == 'i386' for h, _ in host_entries):
                host_entries.append(('i386', 'x86'))
            auto_hosts = [h for h, fam in host_entries
                          if tree.exists('src/isel/%s.lisp' % h) and ('emit%s.lisp' % fam) in rec_files]
            for g in sorted(auto_guests):
                blocked = no_host.get(g, ())
                for h in auto_hosts:
                    if h not in blocked:
                        add_pair(g, h)

    # 4. Remaining src/isel/<guest><host>.lisp pairs recognized by recpairs.cmake when src/rec/guest.lisp exists
    isel_dir = os.path.join(tree.root, 'src', 'isel')
    if 'guest.lisp' in rec_files and os.path.isdir(isel_dir):
        for fn in sorted(os.listdir(isel_dir)):
            m = _REC_PAIR.match(fn)
            if m and not fn.endswith('m.lisp'):
                add_pair(m.group(1), m.group(2))

    # 5. tools/cbcaot/CMakeLists.txt auto guest/regmap instantiations (cbc -> x86, a64, rv64, ...)
    if tree.exists('tools/cbcaot/CMakeLists.txt'):
        cb = tree.text('tools/cbcaot/CMakeLists.txt')
        for m in re.finditer(r'\bxspe_rec_auto_(?:guest|regmap)\s*\([^)]*\s+([a-z0-9]+)\s+([a-z0-9]+)\s*\)', cb):
            add_pair(m.group(1), m.group(2))

    return pairs_by_host


def _isel_hosts(tree, isa_dirs):
    """discover CPU and shader/GPU isel host tile layers in src/isel/"""
    isel_dir = os.path.join(tree.root, 'src', 'isel')
    files = sorted(f for f in os.listdir(isel_dir) if f.endswith('.lisp')) if os.path.isdir(isel_dir) else []
    file_set = set(files)
    cpuhost_isas = sorted(h for h, _ in _cpuhost_entries(tree, isa_dirs))

    # Discover SAT/DEFINSN host tile declarations: DEFINE-ISEL-HOST, DEFINE-HOST-TILES, and INSN-HOST.
    defined_tags, paths = {}, {}
    # DEFINE-FIXED-HOST (accumulator machines) and DEFINE-STACK-HOST derive their tiles from the semantics too
    heads = {'define-isel-host', 'define-host-tiles', 'define-fixed-host', 'define-stack-host'}
    for rel in sorted(set().union(*(tree.sources.heads.get(h, ()) for h in heads))):
        for form in sexp.walk(tree.forms('src/' + rel)):
            if len(form) < 2 or type(form[0]) is not str or form[0] not in heads or type(form[1]) is not str:
                continue
            tag = form[1].lstrip(':')
            target = tag.split('-')[0]
            if tag in ('spu-vec', 'vmx'):
                target = 'ppc'
            defined_tags.setdefault(target, set()).add(tag)
            paths.setdefault(target, set()).add(rel)

    # Also detect DEFINSN-derived (insn-host ...) and SAT state-group (prove-same ...) host layers in src/isel/<isa>.lisp
    for fn in files:
        stem = fn[:-5]
        if stem in isa_dirs or stem == 'i386':
            txt = tree.text('src/isel/' + fn)
            if re.search(r'\(\s*(?:isel:)?insn-host\b', txt):
                defined_tags.setdefault(stem, set()).add('insn-host')
                paths.setdefault(stem, set()).add('isel/' + fn)
            elif re.search(r'\(\s*(?:isel:)?prove-same\b', txt):
                defined_tags.setdefault(stem, set()).add('sat-group')
                paths.setdefault(stem, set()).add('isel/' + fn)

    def size(target):
        sources = paths.get(target, {'isel/' + target + '.lisp'})
        return sum(os.path.getsize(os.path.join(tree.root, 'src', r)) for r in sources)

    # CPU host tile layers: official cpuhost.cmake ISAs + i386 + any other CPU ISA with src/isel/<isa>.lisp
    gpu_stems = {'adreno', 'cuda', 'dxbc', 'dxil', 'i915', 'ir3', 'pica', 'rdna', 'sm89', 'spv', 'usse'}
    gpu_stems.update(t for t in defined_tags if tree.sources.roles.get(t) == 'gpu')
    isel_core_stems = {'tile', 'front', 'glue', 'guest', 'fuse', 'holes', 'egraph', 'hostisa', 'package', 'grv'}
    cpu_names = list((set(cpuhost_isas) | (defined_tags.keys() - gpu_stems)) - isel_core_stems)
    if 'i386.lisp' in file_set and 'i386' not in cpu_names:
        cpu_names.append('i386')
    for fn in files:
        stem = fn[:-5]
        if stem in isa_dirs and stem not in gpu_stems and stem not in isel_core_stems and stem not in cpu_names:
            cpu_names.append(stem)

    cpu_hosts = []
    for name in sorted(cpu_names):
        fn = name + '.lisp'
        has_file = fn in file_set or name in defined_tags
        has_vec = (name + 'vec.lisp') in file_set or (name == 'ppc' and 'cellvec.lisp' in file_set)
        tags = defined_tags.get(name, set())
        cpu_hosts.append({
            'id': name,
            'cpuhost': name in cpuhost_isas or name == 'i386',
            'isel': has_file,
            'sat_host': bool(tags),
            'vec': has_vec,
            'tags': sorted(set(tags)),
            'bytes': size(name) if has_file else 0,
        })

    # GPU/shader host tile layers in src/isel/
    gpu_hosts = []
    for stem in sorted(gpu_stems):
        fn = stem + '.lisp'
        if fn in file_set or stem in defined_tags:
            tags = sorted(defined_tags.get(stem, ()))
            gpu_hosts.append({
                'id': stem,
                'sat_host': bool(tags),
                'tags': sorted(set(tags)),
                'bytes': size(stem),
            })

    # GRV (RVSDG) lowering backends: grv<target>.lisp (excluding shared core/driver files)
    grv_core = {'grv', 'grvexp', 'grvpass', 'grvpeep', 'grvcover', 'grvrules', 'grvrun', 'grvop', 'grvxl', 'grvxlf'}
    grv = []
    for fn in files:
        stem = fn[:-5]
        if stem.startswith('grv') and stem not in grv_core:
            grv.append({'id': stem[3:], 'file': fn, 'bytes': os.path.getsize(os.path.join(isel_dir, fn))})

    return {'cpu': cpu_hosts, 'gpu': gpu_hosts, 'grv': grv}


def _rec_hosts(tree, cpuhost_names):
    """discover native recompiler host backends from src/rec/, cmake/recpairs.cmake, and tools/cbcaot/"""
    rec_dir = os.path.join(tree.root, 'src', 'rec')
    if not os.path.isdir(rec_dir):
        return []
    files = set(os.listdir(rec_dir))
    pairs_by_host = rec_pairs_by_host(tree)

    all_hosts = sorted(set(cpuhost_names) | set(pairs_by_host))
    out = []
    for h in all_hosts:
        emit_file = 'emitx86.lisp' if h == 'i386' else ('emit%s.lisp' % h)
        gen_file = 'genx86.lisp' if h == 'i386' else ('gen%s.lisp' % h)
        has_emit = emit_file in files
        has_gen = gen_file in files
        emit_txt = tree.text('src/rec/' + emit_file) if has_emit else ''
        has_vec = (('vec%s.lisp' % h) in files
                   or ('vec.lisp' in files and (h == 'x86' or 'rec-vec-' in emit_txt)))
        has_space = (('space%s.lisp' % h) in files
                     or ('space.lisp' in files and (h == 'x86' or 'rec-space-' in emit_txt))
                     or 'define-rec-wide-space' in emit_txt)
        has_aot = (('aot%s.lisp' % h) in files
                   or (h != 'i386' and 'aot.lisp' in files and 'rec-aot-emit-thunk' in emit_txt))
        guests = sorted(pairs_by_host.get(h, ()))
        if has_emit and has_gen and len(guests) >= 4:
            tier = 'full'
        elif has_emit and guests:
            tier = 'active'
        else:
            tier = 'isel_only'
        out.append({
            'id': h,
            'tier': tier,
            'emit': has_emit,
            'gen': has_gen,
            'vec': has_vec,
            'space': has_space,
            'aot': has_aot,
            'guests': guests,
        })
    return out


def _resolute_platforms(tree):
    """discover host OS platforms and runtime adapters from tools/ctil/resolute/ and src/hostisa/"""
    res_dir = os.path.join(tree.root, 'tools', 'ctil', 'resolute')
    hostisa_dir = os.path.join(tree.root, 'src', 'hostisa')

    os_list = []
    adapters = []
    has_res = os.path.isdir(res_dir)
    res_dirs = sorted(d for d in os.listdir(res_dir) if os.path.isdir(os.path.join(res_dir, d))) if has_res else []

    # Host OS platforms
    plat_files = set()
    if os.path.isdir(os.path.join(hostisa_dir, 'platform')):
        plat_files = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(hostisa_dir, 'platform')) if f.endswith('.lisp')}

    for p in _OS_PLATFORMS:
        in_res = p in res_dirs
        c_files = 0
        if in_res:
            c_files = sum(1 for f in os.listdir(os.path.join(res_dir, p))
                          if f.endswith(('.c', '.m', '.h')))
        in_hostisa = p in plat_files or (p == 'win32' and 'rawinput.lisp' in (
            os.listdir(os.path.join(hostisa_dir, 'input')) if os.path.isdir(os.path.join(hostisa_dir, 'input')) else []
        ))
        if in_res or in_hostisa:
            os_list.append({
                'id': p,
                'resolute': in_res,
                'hostisa': in_hostisa,
                'files': c_files,
                'done': in_res or in_hostisa,
            })

    # Auxiliary runtime/device resolute adapters (vulkan, metal, dx12, amdgpu, adreno, sdl3, hid, etc.)
    for d in res_dirs:
        if d in _OS_PLATFORMS or d in _RESOLUTE_SKIP:
            continue
        c_files = sum(1 for f in os.listdir(os.path.join(res_dir, d)) if f.endswith(('.c', '.m', '.h')))
        adapters.append({'id': d, 'files': c_files})

    # HostISA subsystem counts (window, input, wait, media)
    subsystems = {}
    for sub in ('window', 'input', 'wait', 'media'):
        sd = os.path.join(hostisa_dir, sub)
        if os.path.isdir(sd):
            subsystems[sub] = sorted(os.path.splitext(f)[0] for f in os.listdir(sd)
                                     if f.endswith('.lisp') and f != 'none.lisp')

    return {'os': os_list, 'adapters': adapters, 'subsystems': subsystems, 'have_resolute': has_res}


def _gpu_presenters(tree):
    """discover host GPU presenters from src/files.cmake (XSPE_GPU STRINGS) and src/present/"""
    fc = tree.text('src/files.cmake')
    m = re.search(r'set_property\s*\(\s*CACHE\s+XSPE_GPU\s+PROPERTY\s+STRINGS\s+([^)]+)\)', fc)
    names = [g for g in (m.group(1).split() if m else []) if g != 'auto']

    # Check which XSPE_GPU branches unconditionally call FATAL_ERROR (refused / bring-up),
    # ignoring nested platform guards such as if(NOT XSPE_PLATFORM STREQUAL "win32") ... endif().
    refused = set()
    blocks = re.split(r'(?m)^\s*(?:if|elseif)\s*\(\s*XSPE_GPU\s+STREQUAL\s+"([^"]+)"\s*\)', fc)
    for i in range(1, len(blocks) - 1, 2):
        gname, body = blocks[i], blocks[i + 1]
        depth = 0
        for line in body.splitlines():
            s = line.strip()
            if re.match(r'^if\s*\(', s):
                depth += 1
            elif re.match(r'^endif\s*\(', s):
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and re.match(r'^else\s*\(', s):
                break
            elif depth == 0 and 'FATAL_ERROR' in s:
                refused.add(gname)

    # Check XSPE_GPU_HAS_RASTER block in src/files.cmake (slice from nearest if( before set(XSPE_GPU_HAS_RASTER ON))
    raster_set = set()
    for m_on in re.finditer(r'set\s*\(\s*XSPE_GPU_HAS_RASTER\s+ON\s*\)', fc):
        pos = fc.rfind('if(', 0, m_on.start())
        if pos >= 0:
            cond = fc[pos:m_on.start()]
            for mm in re.finditer(r'XSPE_GPU\s+MATCHES\s+"\^\(([^)]+)\)\$"', cond):
                raster_set.update(mm.group(1).split('|'))
            for mm in re.finditer(r'XSPE_GPU\s+STREQUAL\s+"([^"]+)"', cond):
                raster_set.add(mm.group(1))

    raw_set = set()
    rw = re.search(r'if\s*\(\s*XSPE_GPU\s+MATCHES\s+"\^\(([^)]+)\)\$"\s*\)\s*set\s*\(\s*XSPE_GPU_RAW\s+ON', fc, re.S)
    if rw:
        raw_set.update(rw.group(1).split('|'))

    out = []
    for g in names:
        if g in refused:
            tier = 'bringup'
        elif g in raster_set:
            tier = 'full'
        else:
            tier = 'presenter'
        out.append({
            'id': g,
            'tier': tier,
            'raw': g in raw_set,
            'raster': g in raster_set and g not in refused,
            'refused': g in refused,
        })
    return out


def measure(tree):
    """measure all 4 host layers from an xspe checkout"""
    isa_dirs = tree.sources.isas
    isel = _isel_hosts(tree, isa_dirs)
    cpuhost_names = [h['id'] for h in isel['cpu'] if h['cpuhost']]
    rec = _rec_hosts(tree, cpuhost_names)
    resolute = _resolute_platforms(tree)
    present = _gpu_presenters(tree)

    isel_sat = sum(1 for h in isel['cpu'] if h['sat_host'])
    rec_native = sum(1 for h in rec if h['tier'] in ('full', 'active'))
    pres_active = sum(1 for g in present if g['tier'] in ('full', 'presenter'))
    os_active = sum(1 for o in resolute['os'] if o['done'])

    # DEFHOST declares an ABI function, not an instruction selector.
    bindings = {}
    for rel in sorted(tree.sources.heads['defhost']):
        package = '.'.join(tree.sources.packages[rel])
        for form in sexp.walk(tree.forms('src/' + rel)):
            if package and len(form) > 1 and form[0] == 'defhost' and type(form[1]) is str:
                bindings.setdefault(package, set()).add(form[1])
    return {
        'bindings': {k: len(v) for k, v in bindings.items()},
        'isel': isel,
        'rec': rec,
        'resolute': resolute,
        'present': present,
        'totals': {
            'isel_cpu': [isel_sat, len(isel['cpu'])],
            'isel_gpu': [sum(1 for h in isel['gpu'] if h['sat_host']), len(isel['gpu'])],
            'rec': [rec_native, len(rec)],
            'os': [os_active, len(resolute['os'])],
            'present': [pres_active, len(present)],
            'all': [isel_sat + rec_native + os_active + pres_active,
                    len(isel['cpu']) + len(rec) + len(resolute['os']) + len(present)],
        },
    }
