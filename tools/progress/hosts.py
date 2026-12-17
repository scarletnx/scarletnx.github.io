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
_REC_CORE_PREFIX = {'emit', 'gen', 'space', 'vec'}
_OS_PLATFORMS = ('unix', 'win32', 'android', 'dos')
_RESOLUTE_SKIP = {'common'}


def _isel_hosts(tree, isa_dirs):
    """discover CPU and shader/GPU isel host tile layers in src/isel/"""
    isel_dir = os.path.join(tree.root, 'src', 'isel')
    files = sorted(f for f in os.listdir(isel_dir) if f.endswith('.lisp')) if os.path.isdir(isel_dir) else []
    file_set = set(files)
    cpuhost_isas = sorted(d for d in isa_dirs if tree.exists('src/%s/cpuhost.cmake' % isa_dirs[d]))

    # Scalar layers predate DEFINE-ISEL-HOST. Keep those as fallbacks,
    # but use the registered target for split and relocated tile sets.
    defined_tags, paths = {}, {}
    heads = {'define-isel-host', 'define-host-tiles'}
    for rel in sorted(set.union(*(tree.sources.heads[h] for h in heads))):
        for form in sexp.walk(tree.forms('src/' + rel)):
            if len(form) < 2 or type(form[0]) is not str or form[0] not in heads or type(form[1]) is not str:
                continue
            tag = form[1].lstrip(':')
            target = tag.split('-')[0]
            if tag in ('spu-vec', 'vmx'):
                target = 'ppc'
            defined_tags.setdefault(target, set()).add(tag)
            paths.setdefault(target, set()).add(rel)

    def size(target):
        sources = paths.get(target, {'isel/' + target + '.lisp'})
        return sum(os.path.getsize(os.path.join(tree.root, 'src', r)) for r in sources)

    # CPU host tile layers: official cpuhost.cmake ISAs + i386 + any other CPU ISA with src/isel/<isa>.lisp
    gpu_stems = {'adreno', 'cuda', 'dxbc', 'dxil', 'i915', 'ir3', 'pica', 'rdna', 'sm89', 'spv', 'usse'}
    gpu_stems.update(t for t in defined_tags if tree.sources.roles.get(t) == 'gpu')
    isel_core_stems = {'tile', 'front', 'glue', 'guest', 'fuse', 'holes', 'egraph', 'hostisa', 'package'}
    cpu_names = list(set(cpuhost_isas) | (defined_tags.keys() - gpu_stems))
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

    # GRV (RVSDG) lowering backends: grv<target>.lisp (excluding core grv.lisp/grvexp/grvpass/grvrules/grvrun)
    grv_core = {'grv', 'grvexp', 'grvpass', 'grvrules', 'grvrun'}
    grv = []
    for fn in files:
        stem = fn[:-5]
        if stem.startswith('grv') and stem not in grv_core:
            grv.append({'id': stem[3:], 'file': fn, 'bytes': os.path.getsize(os.path.join(isel_dir, fn))})

    return {'cpu': cpu_hosts, 'gpu': gpu_hosts, 'grv': grv}


def _rec_hosts(tree, cpuhost_names):
    """discover native recompiler host backends from src/rec/"""
    rec_dir = os.path.join(tree.root, 'src', 'rec')
    if not os.path.isdir(rec_dir):
        return []
    files = set(os.listdir(rec_dir))
    pairs_by_host = {}
    for fn in sorted(files):
        m = _REC_PAIR.match(fn)
        if m and m.group(1) not in _REC_CORE_PREFIX:
            pairs_by_host.setdefault(m.group(2), set()).add(m.group(1))

    all_hosts = sorted(set(cpuhost_names) | set(pairs_by_host))
    out = []
    for h in all_hosts:
        has_emit = ('emit%s.lisp' % h) in files or (h == 'i386' and 'emitx86.lisp' in files)
        has_gen = ('gen%s.lisp' % h) in files or (h == 'i386' and 'genx86.lisp' in files)
        has_vec = ('vec%s.lisp' % h) in files or (h == 'x86' and 'vec.lisp' in files)
        has_space = ('space%s.lisp' % h) in files or (h == 'x86' and 'space.lisp' in files)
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
    names = m.group(1).split() if m else []

    # Check which XSPE_GPU branches call FATAL_ERROR (refused / bring-up)
    refused = set()
    blocks = re.split(r'(?m)^\s*(?:if|elseif)\s*\(\s*XSPE_GPU\s+STREQUAL\s+"([^"]+)"\s*\)', fc)
    for i in range(1, len(blocks) - 1, 2):
        gname, body = blocks[i], blocks[i + 1]
        # stop at next else()/endif()
        body = re.split(r'(?m)^\s*(?:else|endif)\s*\(', body, maxsplit=1)[0]
        if 'FATAL_ERROR' in body:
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
