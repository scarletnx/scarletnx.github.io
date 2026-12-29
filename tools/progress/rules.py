# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress map's rule overrides and OS HLE tables (about.html).

Standard ISAs in src/isa/ are auto-discovered by scan.py; ISAS only holds overrides where an ISA's
macro syntax or file layout is genuinely special. A pick is a dict:
  def      the definition's head (a symbol, or a list of them)
  files    globs under src/isa/<isa> to read (default: the files its files.cmake loads); exclude: to skip
  named    only a definition whose first argument is this symbol ((defparameter *table* ...))
  arg      the argument that names the form (default 1); a list there names several forms, or a list
           of positions; join: a separator that makes one name of them
  rest     every argument from ARG on names forms; col: the column of each row (a table of rows)
  first    of a list, only its first element; heads: the heads of the list arguments (nargs of them)
  pattern  (def "NAME_~D" (values ...)): one name per value
  prefix, suffix   lists: each name is made again with each (a macro that makes NAME-32 and NAME-64)
  sub      (regex, replacement) on each name; lower: fold a name to lower case
  join_arg (position, separator): the argument there, when not nil, is joined to the name
  without, with    option keywords ((:unread ...)) that drop, or that keep, a definition
  plist    {key: value} the definition's keyword arguments must have (None: absent or nil)
  args     {position: [values]}: the argument there (or its first element) must be one of them
  refused  a definition whose whole body is one of these forms ((raise :not-described)) does not count
  unless_doc   a regex: a definition whose doc string matches it ("refused") does not count
  body     n: keep only a definition with a form after its name and its next n arguments
  mention  (in sem) a form is done when its name is a symbol in the files, outside the defs of 'skip'
An entry: kind (cpu, gpu, dsp, vm, api), forms (picks: the table, the total), sem (picks: the forms
that execute), all (every form of the table has its semantics in the same definition), custom (a
function of custom.py measures the ISA, for semantics that select encodings by data or names made in
a loop), apart (forms taken out of the percentage and shown on their own: key, label and either a pick
or a custom.py function that names them; unsem: only those with no semantics; counted: the word for what stays), note (why the rule is approximate: the map's hover title, isas.html).
A form is done when a sem pick gives its name. The reader never expands a macro: a name that a
macro makes at expansion time is repeated here (prefix, suffix) or in custom.py. The comment of each entry is its one line."""

REFUSED = r'refused|not done|not described'

# methods named by RSX's tables: handlers, shared-body handlers, the stencil pairs, the store-only registers

_RSX_METHODS = [
    {'def': 'defmethod-rsx'},
    {'def': 'defmethods-rsx', 'heads': True, 'nargs': 1},
    {'def': 'define-stencil-methods', 'heads': True, 'nargs': 2},
    {'def': 'define-rsx-registers', 'heads': True},
]

_KEL_METHODS = [
    {'def': 'defmethod-kel'},
    {'def': 'defmethods-kel', 'heads': True, 'nargs': 1},
    {'def': 'define-kel-registers', 'heads': True},
    {'def': 'define-kel-unrun', 'heads': True},
]

_C16_SEM = ['sem.lisp', 'sem18.lisp', 'io.lisp']

_PAR = [p + o + '-' for p in ('s', 'q', 'sh', 'u', 'uq', 'uh') for o in ('add16', 'asx', 'sax', 'sub16', 'add8', 'sub8')]

_ALPHA_Q = ['', '/c', '/d', '/m', '/s', '/sc', '/su', '/suc', '/sud', '/sui', '/suic', '/suid', '/suim', '/sum',
            '/sv', '/svc', '/svd', '/svi', '/svic', '/svid', '/svim', '/svm', '/u', '/uc', '/ud', '/um', '/v', '/v.i',
            '/vc', '/vd', '/vm']

_PPC_SEM = [{'def': ['defppu', 'deffp', 'defvmx', 'defvx', 'defva', 'defva-acb', 'defvx3', 'defvx2', 'defvcmp',
                     'defmerge', 'defpack-sat', 'defvmul', 'defvmsum', 'defvf3', 'defvls', 'defcrop', 'def-fp-move',
                     'defps']},
            {'def': 'def-fp-arith'}, {'def': 'def-fp-arith', 'arg': 2},
            {'def': ['def-int-loads', 'def-int-stores', 'def-fp-ldst']}]

_I386_FAM = [{'def': ['define-lxs'], 'arg': 1}, {'def': ['define-lxs'], 'arg': 2},
             {'def': ['define-sreg-stack'], 'arg': 2}, {'def': ['define-sreg-stack'], 'arg': 3},
             {'def': ['define-movs', 'define-stos', 'define-lods', 'define-cmps', 'define-cmpxchg']}]

_FRV_FAM = ['deffrv', 'def-frv-alu-rr', 'def-frv-alu-cc-rr', 'def-frv-alu-ri', 'def-frv-alu-cc-ri',
            'def-frv-calu', 'def-frv-icc-br', 'def-frv-fcc-br', 'def-frv-icc-blr', 'def-frv-fcc-blr',
            'def-frv-icc-bclr', 'def-frv-fcc-bclr', 'def-frv-trap-rr', 'def-frv-trap-ri', 'def-frv-ck',
            'def-frv-cr-op', 'def-frv-fp32-bin', 'def-frv-fp32-un', 'def-frv-fdual-bin', 'def-frv-fdual-un',
            'def-frv-fp64-bin', 'def-frv-fp64-un', 'def-frv-mquad-addsub', 'def-frv-mmul', 'def-frv-mcpx',
            'def-frv-ld-g', 'def-frv-st-g', 'def-frv-ld-f', 'def-frv-st-f', 'def-frv-ld-c', 'def-frv-st-c',
            'def-frv-noop-mem']

_TILE_FAM = ['deftilegx', 'deftilepro', 'def-gx-rr', 'def-gx-ri8', 'def-gx-rsh', 'def-gx-tblidxb',
             'def-gx-mul32', 'def-gx-br', 'def-gx-ld', 'def-gx-st', 'def-gx-v1-bin', 'def-gx-v1-sh',
             'def-gx-v1-dotp', 'def-gx-v2-bin', 'def-gx-v2-sh', 'def-gx-v2-sad', 'def-gx-v4-bin',
             'def-pro-rr', 'def-pro-ri8', 'def-pro-rsh', 'def-pro-tblidxb', 'def-pro-mul16',
             'def-pro-v1', 'def-pro-v2', 'def-pro-v1-sh', 'def-pro-v2-sh', 'def-pro-sad',
             'def-pro-ld', 'def-pro-st', 'def-pro-br', 'def-pro-jump']

ISAS = {
    # AArch32 (A32, T32, T16): sail-arm's encodings (DEFA32ENC, gen/enc.lisp, a few by hand); DEFA32/DEFT32/DEFT16, DEFVFP, the arith/logic/parallel families
    'a32': dict(kind='cpu',
                groups=[{'def': 'defa32enc', 'group': ':set'}],
                forms=[{'def': 'defa32enc'}],
                sem=[{'def': ['defa32', 'deft32', 'deft16']}, {'def': 'defvfp'},
                     {'def': ['def-a32-arith', 'def-a32-logic'], 'suffix': ['-i-a1', '-r-a1', '-rr-a1']},
                     {'def': 'def-parallel', 'arg': 2, 'lower': True, 'prefix': _PAR}]),


    # AArch64: the Sail's encodings (gen/enc.lisp), semantics by DEFA64 on the same name, DEFA64X on a base, DEFA64W per width
    'a64': dict(kind='cpu',
                groups=[{'def': 'defa64enc', 'files': ['gen/enc.lisp'], 'group': ':sail', 'group_re': r'aarch64_(?:instrs_)?([a-z]+)'}],
                forms=[{'def': 'defa64enc', 'files': ['gen/enc.lisp']}],
                sem=[{'def': 'defa64'}, {'def': 'defa64x', 'arg': 2}, {'def': 'defa64w', 'suffix': ['-32', '-64']}]),
    # Adreno ir3: Mesa's ir3 instructions (gen/ir3.lisp, DEFIR3-LEAF of root "#instruction"); DEFIR3SEM by name
    'adreno': dict(kind='gpu',
                   forms=[{'def': 'defir3-leaf', 'files': ['gen/ir3.lisp'], 'args': {2: ['#instruction']}}],
                   sem=[{'def': 'defir3sem'}],
                   # the names xspe refuses with a reason (no public source says what they do): apart, not dropped
                   counted='sourced',
                   apart=[dict(key='nosource', label='no public source', unsem=True,
                               pick={'def': ['defir3none', 'defir3opnone'], 'arg': 2, 'rest': True})],
                   note='counted: the instructions a public source describes; the ones refused by name for lack '
                        'of one are shown apart'),
    # Apple AGX (G13): Mesa's AGX2.xml instructions (gen/isa.lisp, DEFAGX-INSN); DEFAGXSEM in exec.lisp, and aliases whose base has one (custom agx)
    'agx': dict(kind='gpu', custom='agx',
                groups=[{'def': 'defagx-insn', 'files': ['gen/isa.lisp'], 'group': ':group', 'lower': True}],
                note='shader instructions from Mesa AGX2.xml; an alias counts as done when its base instruction has a DEFAGXSEM'),
    # Apple AIR: no intrinsic table beside the semantics, so DEFAIR is both
    'air': dict(kind='api',
                forms=[{'def': 'defair'}], all=True,
                note='no independent AIR intrinsic table in the repo: the forms are the DEFAIR definitions, all green'),
    # Alpha: binutils' encodings (DEFALPHAENC, gen/opcodes.lisp); DEFALPHA, DEFOPR (+ .I), DEFFP over the /qualifier family, DEFBYTEOPS
    'alpha': dict(kind='cpu',
                groups=[{'def': 'defalphaenc', 'group': ':ext'}],
                  forms=[{'def': 'defalphaenc'}],
                  sem=[{'def': 'defalpha'},
                       {'def': ['defopr', 'defcmov', 'defminmax', 'deflockld', 'deflockst', 'defbr', 'defjump',
                                'deffcmov', 'deffbr'], 'suffix': ['', '.i']},
                       {'def': 'deffp', 'suffix': _ALPHA_Q},
                       {'def': 'defbyteops', 'lower': True, 'prefix': ['ext', 'ins', 'msk'],
                        'suffix': ['l', 'h', 'l.i', 'h.i']}]),
    # Am29000 (Am29000, Am29050): binutils' encodings (DEFA29KENC, gen/opcodes.lisp); DEFA29K, DEF-A29K-RI / -AS (+ .I)
    'amd29k': dict(kind='cpu',
                   groups=[{'def': 'defa29kenc', 'group': ':in'}],
                   forms=[{'def': 'defa29kenc'}],
                   sem=[{'def': 'defa29k'}, {'def': ['def-a29k-ri', 'def-a29k-as'], 'suffix': ['', '.i']}]),
    # ARC (ARC700, ARC EM, ARC HS): binutils' encodings (DEFARCENC, gen/opcodes.lisp); ARC-EMIT-BODY dispatch on :bin (custom arc)
    'arc': dict(kind='cpu', custom='arc',
                groups=[{'def': 'defarcenc', 'files': ['gen/opcodes.lisp'], 'group': 2}]),
    # AVM1: [SWF19]'s ActionRecord table *avm1-optab* (optab.lisp, column 1), DEFAVM1 on the same mnemonic
    'avm1': dict(kind='vm',
                 forms=[{'def': 'defparameter', 'named': '*avm1-optab*', 'arg': 2, 'col': 1, 'files': ['optab.lisp']}],
                 sem=[{'def': 'defavm1'}]),
    # AVM2: [AVM2]'s opcode table *avm2-optab* (optab.lisp, column 1), DEFAVM2 and DEF-AVM2-IF2 on the same mnemonic
    'avm2': dict(kind='vm',
                 forms=[{'def': 'defparameter', 'named': '*avm2-optab*', 'arg': 2, 'col': 1, 'files': ['optab.lisp']}],
                 sem=[{'def': ['defavm2', 'def-avm2-if2']}]),
    # Atmel AVR: binutils' encodings (DEFAVRENC, gen/opcodes.lisp); DEFAVR on the same name
    'avr': dict(kind='cpu',
                groups=[{'def': 'defavrenc', 'group': ':ext'}],
                forms=[{'def': 'defavrenc'}],
                sem=[{'def': 'defavr'}]),
    # Blackfin DSP: binutils' encodings (DEFBFINENC, gen/opcodes.lisp); DEFBFIN16 and DEFBFIN32 by name
    'bfin': dict(kind='dsp',
                 groups=[{'def': 'defbfinenc', 'group': ':width'}],
                 forms=[{'def': 'defbfinenc'}],
                 sem=[{'def': ['defbfin16', 'defbfin32']}]),
    # BPF (cBPF and eBPF): gen/opcodes.lisp's DEFBPF rows verified against flow/alu/memory dispatch (custom bpf)
    'bpf': dict(kind='vm', custom='bpf'),
    # TI TMS320C6x DSP: binutils' encodings (DEFC6XENC, gen/opcodes.lisp); DEFC6X on the same name
    'c6x': dict(kind='dsp',
                groups=[{'def': 'defc6xenc', 'group': ':fu'}],
                forms=[{'def': 'defc6xenc'}],
                sem=[{'def': 'defc6x'}]),
    # the C bitcode: xspe's own ISA, its definitions are its specification (DEFCBC, DEFCBCW per width 8-64, DEFCBCF 32/64, DEFCBCAMO)
    'cbc': dict(kind='vm', all=True,
                forms=[{'def': 'defcbc'},
                       {'def': 'defcbcw', 'suffix': ['8', '16', '32', '64']},
                       {'def': 'defcbcamo', 'suffix': ['8', '16', '32', '64']},
                       {'def': 'defcbcf', 'suffix': ['32', '64']}],
                note='xspe\'s own ISA: the definitions are the table, so every form has semantics'),
    # CDC 160/160-A (12-bit PP): the codes of ops.lisp (C12OP, C12OPS rows, C160-GROUP's modes), a name mentioned in the semantic files
    'cdc12': dict(kind='cpu',
                  forms=[{'def': 'c12op', 'files': ['ops.lisp']},
                         {'def': 'c12ops', 'col': 0, 'files': ['ops.lisp']},
                         {'def': 'c160-group', 'files': ['ops.lisp'], 'plist': {':no-n': None, ':only-160': None},
                          'suffix': ['n', 'd', 'i', 'f', 'b', 'm', 'c', 's']},
                         {'def': 'c160-group', 'files': ['ops.lisp'], 'plist': {':only-160': 't'},
                          'suffix': ['n', 'd', 'i', 'f', 'b']},
                         {'def': 'c160-group', 'files': ['ops.lisp'], 'plist': {':no-n': 't'},
                          'suffix': ['d', 'i', 'f', 'b', 'm', 'c', 's']}],
                  sem=[{'mention': True, 'files': ['sem.lisp', 'io.lisp'], 'skip': ['defmacro', 'defun']}],
                  note='a C160-GROUP with both :no-n and :only-160 is not in the table; DEFC12-GROUP rows are read by mention'),
    # CDC 1700 / Cyber 18: the codes of ops.lisp (C16OPS rows), a name mentioned in the semantic files (DEFC16, DEFIREG, DEFESKIPS rows)
    'cdc16': dict(kind='cpu',
                  forms=[{'def': 'c16ops', 'arg': 3, 'rest': True, 'col': 0, 'files': ['ops.lisp']}],
                  sem=[{'mention': True, 'files': _C16_SEM, 'skip': ['defmacro', 'defun']}]),
    # CDC 1604/3600 (48-bit) and CDC 3300 (24-bit): the codes of ops.lisp (C48OPS rows), DEFC48 and DEFC48-24 on the same name
    'cdc48': dict(kind='cpu',
                  forms=[{'def': 'c48ops', 'arg': 2, 'rest': True, 'col': 0, 'files': ['ops.lisp']}],
                  sem=[{'def': ['defc48', 'defc48-24']}]),
    # CDC 6600 / Cyber 170 CP (60-bit): the codes of ops.lisp (C60OPS rows), DEFC60 and DEFINCR's eight forms per prefix
    'cdc60': dict(kind='cpu',
                  forms=[{'def': 'c60ops', 'arg': 2, 'rest': True, 'col': 0, 'files': ['ops.lisp']}],
                  sem=[{'def': 'defc60'},
                       {'def': 'defincr', 'suffix': ['-ak', '-bk', '-xk', '-xb', '-ab', '-amb', '-bb', '-bmb']}]),
    # Axis ETRAX CRIS: binutils' encodings (DEFCRISENC, gen/opcodes.lisp); DEFCRIS on the same name
    'cris': dict(kind='cpu',
                 groups=[{'def': 'defcrisenc', 'group': ':ext'}],
                 forms=[{'def': 'defcrisenc'}],
                 sem=[{'def': 'defcris'}]),
    # C-SKY (V1, V2): binutils' encodings (DEFCSKYENC, gen/opcodes.lisp); DEFCSKY on the same name
    'csky': dict(kind='cpu',
                 groups=[{'def': 'defcskyenc', 'group': ':in'}],
                 forms=[{'def': 'defcskyenc'}],
                 sem=[{'def': 'defcsky'}]),
    # CUDA PTX: no table beside the semantics (grammar.lisp registers each instruction DEFCUDA defines), so DEFCUDA is both
    'cuda': dict(kind='api',
                 forms=[{'def': 'defcuda'}], all=True,
                 note='no independent PTX table in the repo: the forms are the DEFCUDA definitions, all green'),
    # CDC Cyber 180 (Virtual State): 16-bit and 32-bit instructions in ops.lisp (DEFC180-16, DEFC180-32)
    'cy180': dict(kind='cpu', all=True,
                  forms=[{'def': ['defc180-16', 'defc180-32'], 'files': ['ops.lisp']}],
                  note='no outside table: the definitions in ops.lisp are the table'),
    # CDC Cyber 200/205: scalar (DEFC200-RR/RI in ops.lisp) and vector (DEFC200-VEC in vec.lisp) instructions
    'cy200': dict(kind='cpu', all=True,
                  forms=[{'def': ['defc200-rr', 'defc200-ri', 'defc200-vec']}],
                  note='no outside table: the definitions in ops.lisp and vec.lisp are the table'),
    # Dalvik DEX: gen/opcodes.lisp's DEFDEX rows verified against flow/object/number dispatch (custom dex)
    'dex': dict(kind='vm', custom='dex'),
    # Direct3D 12: the IDL methods (gen/cmds.lisp DX12-COMMAND interface + method, from DirectX-Headers), DEFDX12 on (interface method)
    'dx12': dict(kind='api',
                groups=[{'def': 'dx12-command', 'files': ['gen/cmds.lisp'], 'arg': [1, 2], 'group': 1}],
                 forms=[{'def': 'dx12-command', 'files': ['gen/cmds.lisp'], 'arg': [1, 2], 'join': '::'}],
                 sem=[{'def': 'defdx12', 'join': '::'}]),
    # DXBC: gen/ops.lisp's opcodes (DEFCONSTANT +dxbc-op-NAME+), DEFDXBC on NAME (_ as -, a .lo/.hi/.q/.r/.sin/.cos part dropped)
    'dxbc': dict(kind='api',
                 forms=[{'def': 'defconstant', 'files': ['gen/ops.lisp'], 'sub': (r'^\+dxbc-(?:op-(.*)\+|.*)$', r'\1')}],
                 sem=[{'def': 'defdxbc', 'sub': ('_', '-')},
                      {'def': 'defdxbc', 'sub': (r'\..*$', '')}],
                 note='the table is the SM 5 opcodes gen/ops.lisp holds, not all of them; control flow and '
                      'declarations (if, loop, dcl-*) are handled by the translator without DEFDXBC and show grey'),
    # DXIL: gen/ops.lisp's dx.op opcodes and LLVM 3.7 binop/cast/icmp/fcmp codes (DEFCONSTANT +dxop-+ ...), DEFDXIL mapped to them
    'dxil': dict(kind='api',
                 forms=[{'def': 'defconstant', 'files': ['gen/ops.lisp'],
                         'sub': (r'^\+(?:bc|cst|dxil|func|md|mod|pa|type|vst)-.*$', '')}],
                 sem=[{'def': 'defdxil', 'sub': (r'[._]', '-'), 'prefix': ['+', '+binop-', '+dxop-', '+cast-'], 'suffix': ['+']},
                      {'def': 'defdxil', 'sub': (r'^atomic\.(?!cas$).*$', 'atomicbinop'), 'prefix': ['+dxop-'], 'suffix': ['+']},
                      {'def': 'defdxil', 'sub': (r'^atomic\.cas$', 'atomiccmpxchg'), 'prefix': ['+dxop-'], 'suffix': ['+']}],
                 note='the table is the opcodes gen/ops.lisp copies from DxilConstants.h and LLVM 3.7, not every '
                      'dx.op; the float binops (fadd ...) share the integer codes; resource, sampling and system-value '
                      'ops are lowered outside DEFDXIL and show grey'),
    # Adapteva Epiphany: CGEN encodings (DEFEPENC, gen/opcodes.lisp); DEFEP lists and conditional branches/moves in flow.lisp
    'epiphany': dict(kind='cpu',
                     groups=[{'def': 'defepenc', 'group': ':len'}],
                     forms=[{'def': 'defepenc'}],
                     sem=[{'def': 'defep'}, {'mention': True, 'files': ['flow.lisp'], 'skip': ['defepenc']}]),
    # Zilog eZ80: five generated opcode tables (DEFEZ80OP/CB/ED/DD/FD) matched against DEFEZ80SEM (custom ez80)
    'ez80': dict(kind='cpu', custom='ez80'),
    # Fujitsu FR-V: binutils' encodings (DEFFRVENC, gen/opcodes.lisp); DEFFRV and its family macros by name
    'frv': dict(kind='cpu',
                groups=[{'def': 'deffrvenc', 'group': ':ext'}],
                forms=[{'def': 'deffrvenc'}],
                sem=[{'def': _FRV_FAM}]),
    # Game Boy SM83: the generated opcode tables (gen/opcodes.lisp, DEFGBSM83OP and the CB page DEFGBSM83CB, by code);
    # DEFINE-GBSM83-OPCODES gives every row its semantics from its mnemonic and refuses to build otherwise
    'gbsm83': dict(kind='cpu', all=True,
                   forms=[{'def': 'defgbsm83op', 'sub': ['^#x', ''], 'prefix': ['op-'], 'files': ['gen/opcodes.lisp']},
                          {'def': 'defgbsm83cb', 'sub': ['^#x', ''], 'prefix': ['cb-'], 'files': ['gen/opcodes.lisp']}],
                   note='each row has its semantics by construction: the build fails on a mnemonic with none'),
    # GameCube DSP: the opcode and extended-opcode tables (DEFGCDSPENC, DEFGCDSPEXT, gen/opcodes.lisp); DEFGCDSP, DEFGCDSPX by name
    'gcdsp': dict(kind='dsp',
                  forms=[{'def': 'defgcdspenc'}, {'def': 'defgcdspext', 'prefix': ['ext.']}],
                  sem=[{'def': 'defgcdsp'}, {'def': 'defgcdspx', 'prefix': ['ext.']}]),
    # GCN: the GCN3 guide's opcodes (gen/enc.lisp, DEFGCNOP; a name in two encodings is one form); DEFGCNSEM / -HAND by name
    'gcn': dict(kind='gpu',
                groups=[{'def': 'defgcnop', 'files': ['gen/enc.lisp'], 'group': 2}],
                forms=[{'def': 'defgcnop', 'files': ['gen/enc.lisp']}],
                sem=[{'def': ['defgcnsem', 'defgcnsem-hand']}],
                note='lane (ALU) semantics only: memory, image, export and flow forms are translated in src/isel, not counted'),
    # PS2 GS: its general registers (DEFGSREG); done with a body, or when drawing reads it (GREG NAME)
    'gs': dict(kind='gpu',
               forms=[{'def': 'defgsreg'}],
               sem=[{'def': 'defgsreg', 'body': 2}, {'def': 'greg'}],
               note='a register that only configures is done when draw.lisp or a transfer reads it with GREG'),
    # GX: declarative DEF-GX-CMD / DEFBPREG / DEFCPREG / DEFXFREG (with legacy FIFO/BP dispatch fallback, custom gx)
    'gx': dict(kind='gpu', custom='gx',
               note='declarative GX commands (DEFGXCMD) and BP/CP/XF registers (DEFBPREG/DEFCPREG/DEFXFREG), with legacy FIFO dispatch fallback'),
    # SceGxm as commands: DEFGXM per call, its body the effect on the state
    'gxm': dict(kind='api',
                forms=[{'def': 'defgxm'}],
                all=True,
                note='the commands are their own table; the Vita panel counts the rest of sceGxm by NID'),
    # Hitachi/Renesas H8/300, H8S, H8SX: binutils' encodings (DEFH8ENC, gen/opcodes.lisp); DEFH8, bitop/bcc/mova families
    'h8300': dict(kind='cpu',
                  groups=[{'def': 'defh8enc', 'group': ':in'}],
                  forms=[{'def': 'defh8enc'}],
                  sem=[{'def': ['defh8', 'def-h8-mova-short', 'def-h8-mova-reg']},
                       {'def': ['def-h8-bitop-rw', 'def-h8-bitop-r'], 'suffix': ['.i3.rd8', '.i3.ind', '.i3.a8']},
                       {'def': ['def-h8-bitop-rw-reg', 'def-h8-bitop-r-reg'], 'suffix': ['.rs8.rd8', '.rs8.ind', '.rs8.a8']},
                       {'def': 'def-h8-bcc', 'suffix': ['.r8', '.r16']}]),
    # Hexagon: QEMU's instructions (DEFHEXINSN, gen/insns.lisp, gen/hvx.lisp) carry their semantics; done unless the refusal goldens name it
    'hexagon': dict(kind='dsp', custom='hexagon',
                groups=[{'def': 'defhexinsn', 'group': ':class'}],
                    note='the semantics are QEMU\'s, in the table itself; the refused ones are read from the goldens '
                         'tests/golden/hexagon_refusals_v*.out (v68, v73, v79): a form refused only in another model shows green'),
    # HP PA-RISC: QEMU's insns.decode encodings (DEFHPPAENC, gen/opcodes.lisp); DEFHPPA and FP macros by :op (custom hppa)
    'hppa': dict(kind='cpu', custom='hppa'),
    # IA-32: the SDM's 32-bit rows, DEFX86 forms (gen/, sysforms, x86's *X87-FORMS*) and the rows *X86-UNREAD* lists; a form without (:unread)/(:absent) executes
    'i386': dict(kind='cpu', custom='i386',
                 note='the forms a model lacks are made :absent at expansion (not seen): every row counts for the i686 '
                      'description; rows of *X86-UNREAD* that are no DEFX86 count grey',
                 forms=[{'def': 'defx86'}] + _I386_FAM,
                 sem=[{'def': 'defx86', 'without': [':unread', ':absent']}] + _I386_FAM),
    # Intel EU: Mesa's EU opcodes (gen/eu.lisp, DEFI915-OP); DEFI915-SEM by its opcode (the name before a '.')
    'i915': dict(kind='gpu',
                 forms=[{'def': 'defi915-op', 'files': ['gen/eu.lisp']}],
                 sem=[{'def': 'defi915-sem', 'sub': (r'\..*$', '')}],
                 note="the EU's opcodes only; genxml's commands (gen/cmds.lisp) are written by the host back end, not run, so not counted"),

    # IA-64: binutils' encodings (DEFIA64ENC, gen/opcodes.lisp); DEFIA64 selects them by mnemonic base, operand kinds and completers (custom ia64)
    'ia64': dict(kind='cpu', custom='ia64',
                groups=[{'def': 'defia64enc', 'group': ':type'}],),
    # JVM: [JVMS21]'s opcode tables *jvm-optab* and *jvm-wide-optab* (optab.lisp), DEFJVM (and its :wide forms),
    # DEFJVM-N's numbered family, DEFALOAD, DEFASTORE, DEFINVOKE, DEFRETURN on the same mnemonic
    'jvm': dict(kind='vm',
                forms=[{'def': 'defparameter', 'named': '*jvm-optab*', 'arg': 2, 'col': 1, 'files': ['optab.lisp']},
                       {'def': 'defparameter', 'named': '*jvm-wide-optab*', 'arg': 2, 'col': 1, 'prefix': ['wide-'],
                        'files': ['optab.lisp']}],
                sem=[{'def': 'defjvm', 'first': True},
                     {'def': 'defjvm', 'prefix': ['wide-']},
                     {'def': 'defjvm-n', 'pattern': True},
                     {'def': ['defaload', 'defastore', 'definvoke', 'defreturn']}],
                note='a wide form is done when its mnemonic has a DEFJVM ((:wide) or (name :wide) not told apart); '
                     '(defjvm (iinc :wide) ...) also counts the plain form'),
    # LatticeMico32: binutils' encodings (DEFLM32ENC, gen/opcodes.lisp); DEFLM32 on the same name
    'lm32': dict(kind='cpu',
                 groups=[{'def': 'deflm32enc', 'group': ':ext'}],
                 forms=[{'def': 'deflm32enc'}],
                 sem=[{'def': ['deflm32', 'define-lm32-load', 'define-lm32-store']}]),
    # LoongArch (LA32, LA64): binutils' encodings (DEFLAENC, gen/opcodes.lisp); DEFLA and FP/atomic/bound macros by name
    'loongarch': dict(kind='cpu',
                      groups=[{'def': 'deflaenc', 'group': ':feat'}],
                      forms=[{'def': 'deflaenc'}],
                      sem=[{'def': ['defla', 'define-la-fp-bin', 'define-la-fma', 'define-la-minmax',
                                    'define-la-minmaxa', 'define-la-fcmp', 'define-la-ftint', 'define-la-bound-ld',
                                    'define-la-bound-st', 'define-la-amcas', 'define-la-amo']}]),
    # Mitsubishi/Renesas M32R: binutils' encodings (DEFM32RENC, gen/opcodes.lisp); DEFM32R on the same name
    'm32r': dict(kind='cpu',
                 groups=[{'def': 'defm32renc', 'group': ':ext'}],
                 forms=[{'def': 'defm32renc'}],
                 sem=[{'def': 'defm32r'}]),
    # 6502 family: DEFOP's (mode opcode) rows, keyed by opcode; no model leaves an opcode undefined (exec.lisp)
    'm6502': dict(kind='cpu', all=True,
                  forms=[{'def': 'defop', 'arg': 4, 'col': 1, 'sub': ['^#x', '$']}],
                  note='the definitions are the table; an opcode the NMOS and CMOS models use differently is one cell; '
                       'the CMOS NOPs and bit ops (DEFNOPS1, DEFBITOPS) are made by loops and not counted'),
    # m68k: binutils' encodings (DEFM68KENC, gen/opcodes.lisp); DEFM68K(*), families by name, the cc and FPU families made at expansion (custom m68k)
    'm68k': dict(kind='cpu', custom='m68k',
                 note='DEF-BCC, DEF-DBCC, DEF-SCC, DEF-TRAPCC and DEFINE-FPU make their names at expansion: '
                      'the custom measure repeats their loops (names over *CONDITIONS*, F-line encodings)',
                 forms=[{'def': 'defm68kenc'}],
                 sem=[{'def': ['defm68k', 'defm68k*']},
                      {'def': 'def-shift', 'arg': 2, 'lower': True,
                       'suffix': ['b.i.d', 'w.i.d', 'l.i.d', 'b.d.d', 'w.d.d', 'l.d.d', 'w.ea']},
                      {'mention': True, 'skip': ['defm68kenc'], 'exclude': ['asm.lisp', 'cost.lisp', 'enc.lisp', 'exec.lisp', 'gen/*']}]),
    # Mali: Arm's Valhall XML (gen/valhall.lisp, DEFVA-INS name.variant) and Mesa's Bifrost XML (gen/bifrost.lisp, DEFBI-INS); DEFMALISEM by name, on Bifrost as its *FMA/+ADD unit forms
    'mali': dict(kind='gpu',
                groups=[{'def': 'defva-ins', 'group': ':unit'}, {'def': 'defbi-ins', 'group': ':unit'}],
                 forms=[{'def': 'defva-ins', 'files': ['gen/valhall.lisp'], 'join_arg': (2, '.')},
                        {'def': 'defbi-ins', 'files': ['gen/bifrost.lisp']}],
                 sem=[{'def': 'defmalisem', 'prefix': ['', '*', '+']}],
                 note='ALU semantics only (defmalisem); a Bifrost form counts when its name is the semantics with a unit prefix (* or +)'),
    # Xilinx MicroBlaze: binutils' encodings (DEFMBENC, gen/opcodes.lisp); DEFMB on the same name
    'microblaze': dict(kind='cpu',
                       groups=[{'def': 'defmbenc', 'group': ':ext'}],
                       forms=[{'def': 'defmbenc'}],
                       sem=[{'def': ['defmb', 'mb-def-vload']}]),
    # MIPS (R3000A, VR4300, R5900, Allegrex, RSP): binutils' and the hand tables (DEFMIPSENC, DEFRSPENC-TABLE); DEFMIPS and the families (custom mips)
    'mips': dict(kind='cpu', custom='mips',
                groups=[{'def': 'defmipsenc', 'group': ':in'}],
                 note='DEFINE-FP-TO-INTS and DEFINE-FP-COMPARES make names at expansion (repeated in the custom measure); '
                      'a DEFMIPS whose body only refuses counts as grey; DEFINE-R3K-ABSENT-COP names count by mention',
                 forms=[{'def': 'defmipsenc'}],
                 sem=[{'def': 'defmips'},
                      {'def': 'vu-fmac-family', 'suffix': ['', 'i', 'q', 'x', 'y', 'z', 'w', 'a', 'ai', 'aq', 'ax', 'ay',
                                                           'az', 'aw']},
                      {'def': 'vu-minmax-family', 'suffix': ['', 'i', 'x', 'y', 'z', 'w']},
                      {'def': 'vu-cvt-family', 'suffix': ['0', '4', '12', '15']},
                      {'mention': True, 'skip': ['defmipsenc', 'defrspenc-table'],
                       'exclude': ['asm.lisp', 'cost.lisp', 'enc.lisp', 'exec.lisp', 'gen/*', '*enc.lisp']}]),
    # Maxwell MME: the macro unit's operations (DEFINSN mme, DEFALU, DEFALU-ZERO in insn.lisp): a hand table, each with its body
    'mme': dict(kind='gpu',
                forms=[{'def': 'definsn', 'arg': 2}, {'def': ['defalu', 'defalu-zero']}],
                all=True,
                note='no outside table: the total is the hand-written description itself (from envytools), every form with its semantics'),
    # Turing MME2: Mesa's ALU operations (gen/enc.lisp, DEFMME2ENUM alu-op); done when insn.lisp's bundle names it (MME2-ALU's body per operation)
    'mme2': dict(kind='gpu',
                 forms=[{'def': 'defmme2enum', 'args': {1: ['alu-op']}, 'arg': 2, 'rest': True, 'first': True}],
                 sem=[{'mention': True, 'skip': ['defmme2enum']}],
                 note="the bundle's ALU operations only (its one encoding is a single form); an operation counts when insn.lisp names it"),
    # Matsushita MN10300 / AM33: binutils' encodings (DEFMNENC, gen/opcodes.lisp); DEFMN-FAMILY and branch/parallel macros by :op (custom mn10300)
    'mn10300': dict(kind='cpu', custom='mn10300',
                    groups=[{'def': 'defmnenc', 'group': ':mach'}]),
    # TI MSP430 / MSP430X: binutils' encodings (DEFMSP430ENC, gen/opcodes.lisp); DEFMSP430 and DEFMSP430-JMP by name
    'msp430': dict(kind='cpu',
                   groups=[{'def': 'defmsp430enc', 'group': ':ext'}],
                   forms=[{'def': 'defmsp430enc'}],
                   sem=[{'def': ['defmsp430', 'defmsp430-jmp']}]),
    # Metal: the framework headers' methods (gen/cmds.lisp MTL-COMMAND protocol + selector), DEFMTL on (protocol selector)
    'mtl': dict(kind='api',
                groups=[{'def': 'mtl-command', 'files': ['gen/cmds.lisp'], 'arg': [1, 2], 'group': 1}],
                forms=[{'def': 'mtl-command', 'files': ['gen/cmds.lisp'], 'arg': [1, 2], 'join': '::'}],
                sem=[{'def': 'defmtl', 'join': '::'}]),
    # DS 2D engines: hardware I/O registers read via REG16/REG32 and dispatched by E2D-IO-WRITE/READ (custom nds2d)
    'nds2d': dict(kind='gpu', custom='nds2d',
                  note='register-driven 2D engines (no command stream): counted from hardware I/O register offsets accessed across state.lisp, line.lisp, obj.lisp and cap.lisp'),
    # Andes NDS32: binutils' encodings (DEFNDSENC, gen/opcodes.lisp); DEFNDS and DEFINE-NDS-KDM by name
    'nds32': dict(kind='cpu',
                  groups=[{'def': 'defndsenc', 'group': ':ext'}],
                  forms=[{'def': 'defndsenc'}],
                  sem=[{'def': ['defnds', 'define-nds-kdm']}]),
    # DS geometry engine: its commands (DEFGX, GBATEK's set), each with its body
    'ndsgx': dict(kind='gpu',
                  forms=[{'def': 'defgx'}],
                  sem=[{'def': 'defgx', 'unless_doc': REFUSED}],
                  note='the commands are their own table'),
    # Altera/Intel Nios II (R1, R2): binutils' encodings (DEFNIOS2ENC, gen/opcodes.lisp); DEFNIOS2 on the same name
    'nios2': dict(kind='cpu',
                  groups=[{'def': 'defnios2enc', 'arg': 2, 'group': 1}],
                  forms=[{'def': 'defnios2enc', 'arg': 2}],
                  sem=[{'def': 'defnios2'}]),
    # National Semiconductor NS32000: binutils' encodings (DEFNS32KENC, gen/opcodes.lisp); DEFNS32K, B/W/D and cc/FP families (custom ns32k)
    'ns32k': dict(kind='cpu', custom='ns32k',
                  groups=[{'def': 'defns32kenc', 'group': ':in'}],
                  forms=[{'def': 'defns32kenc'}],
                  sem=[{'def': 'defns32k'}, {'def': 'def-ns32k-bwd', 'suffix': ['b', 'w', 'd']}]),
    # NV2A Kelvin: the methods (handlers, store-only registers, DEFINE-KEL-UNRUN), done when a handler or a read names them; vp: the vertex program opcodes (DEFNVP)
    'nv2a': dict(kind='gpu',
                 forms=_KEL_METHODS + [{'def': 'defnvp', 'arg': 2, 'prefix': ['vp:']}],
                 sem=[{'mention': True, 'skip': ['define-kel-registers', 'define-kel-unrun']},
                      {'def': 'defnvp', 'arg': 2, 'prefix': ['vp:'], 'unless_doc': REFUSED}],
                 note='a store-only register counts as done when a body or a derive reads it; the unrun list '
                      'is grey'),
    # OpenRISC 1000: binutils' encodings (DEFOR1KENC, gen/opcodes.lisp); DEFOR1K on the same name
    'or1k': dict(kind='cpu',
                 groups=[{'def': 'defor1kenc', 'group': ':ext'}],
                 forms=[{'def': 'defor1kenc'}],
                 sem=[{'def': 'defor1k'}]),
    # PDP-11: binutils' opcodes (DEFPDP11ENC, gen/opcodes.lisp); DEFPDP11, DEFPDP11*, DEFUNARY, DEFBRANCH, DEFCCOP(S) by name
    'pdp11': dict(kind='cpu',
                  forms=[{'def': 'defpdp11enc'}],
                  sem=[{'def': ['defpdp11', 'defpdp11*', 'defunary', 'defbranch', 'defccop']},
                       {'mention': True, 'skip': ['defpdp11enc'],
                        'exclude': ['asm.lisp', 'cost.lisp', 'enc.lisp', 'exec.lisp', 'gen/*']}]),
    # PICA200 shader: DEFPICA per encoding (ScarletNX's pica.decode); a body of (raise :unsupported) and a doc "refused" has none
    'pica': dict(kind='gpu',
                 forms=[{'def': 'defpica'}],
                 sem=[{'def': 'defpica', 'unless_doc': REFUSED}]),
    # PM4: no opcode table beside the packets, so DEFPM4 (a type-3 opcode's semantics) is both
    'pm4': dict(kind='gpu',
                forms=[{'def': 'defpm4'}], all=True,
                note='no PM4 opcode table in the repo: the forms are the DEFPM4 packets, all green'),
    # PowerPC: no whole-ISA table; the described forms (DEFPPU and the VMX/FP family macros) plus binutils' paired singles (gen/ps.lisp, DEFPS)
    'ppc': dict(kind='cpu', custom='ppc',
                forms=[{'def': 'defppcenc'}] + _PPC_SEM,
                sem=_PPC_SEM,
                note='no table of the whole ISA in the repo: the forms are the described ones and the paired '
                     'singles of gen/ps.lisp (binutils), so only the paired singles can show grey'),
    # PS1 GPU: GP0 and GP1 commands (DEFGP0, DEFGP1), each with its body; no fuller table in the tree
    'psxgpu': dict(kind='gpu',
                   forms=[{'def': 'defgp0', 'prefix': ['gp0:']}, {'def': 'defgp1', 'prefix': ['gp1:']}],
                   all=True,
                   note='the commands are their own table: every one defined has a body'),
    # R700: the guide's instruction-field values (gen/enc.lisp, DEFR7ENUM of cf_inst, alu_inst, vtx_inst, tex_inst, mem_op); executor dispatch in alu/cf/fetch.lisp (custom r700)
    'r700': dict(kind='gpu', custom='r700',
                 groups=[{'def': 'defr7enum', 'files': ['gen/enc.lisp'], 'arg': 4, 'group': 1}],
                 note='counted from the executor dispatch in alu.lisp, cf.lisp and fetch.lisp (64-bit FP ALU and unimplemented TEX query opcodes refuse at run time and show grey)'),
    # RDNA: AMD's opcode tables of the three generations (gen/rdna1-3.lisp, add/*.lisp), the union by name; DEFRDNASEM / -HAND lane semantics by name
    'rdna': dict(kind='gpu',
                groups=[{'def': 'defrdnaenc', 'files': ['gen/rdna1.lisp', 'gen/rdna2.lisp', 'gen/rdna3.lisp', 'add/*.lisp'], 'group': 2}],
                 forms=[{'def': 'defrdnaenc', 'files': ['gen/rdna1.lisp', 'gen/rdna2.lisp', 'gen/rdna3.lisp', 'add/*.lisp']}],
                 sem=[{'def': ['defrdnasem', 'defrdnasem-hand'], 'files': ['gen/sem-*.lisp', 'sem.lisp']},
                      {'def': 'def-rdna-lshl-add', 'files': ['sem.lisp']}],
                 note='lane (ALU) semantics only: memory, image, export and flow forms are translated in src/isel (amdspvt), not counted'),
    # N64 RDP: its commands (DEFRDP, one per opcode); an unknown opcode is refused at run time, so every defined one runs
    'rdp': dict(kind='gpu',
                forms=[{'def': 'defrdp'}],
                sem=[{'def': 'defrdp', 'unless_doc': REFUSED}],
                note='the commands are their own table (a gap inside one is counted at run time, not here)'),
    # RSX: the methods of its tables (handlers + store-only registers), done when a handler or a read (mreg) names them; vp:/fp: the program opcodes (DEFVP, DEFFP), done unless the doc says "not done"
    'rsx': dict(kind='gpu',
                groups=[{'def': d, 'group': 'name', 'group_re': r'^(nv[0-9a-f]{4})'} for d in ('defmethod-rsx', 'defmethods-rsx')],
                forms=_RSX_METHODS + [{'def': 'defvp', 'arg': 2, 'prefix': ['vp:']},
                                      {'def': 'deffp', 'prefix': ['fp:']}],
                sem=[{'mention': True, 'skip': ['define-rsx-registers']},
                     {'def': 'defvp', 'arg': 2, 'prefix': ['vp:'], 'unless_doc': REFUSED},
                     {'def': 'deffp', 'prefix': ['fp:'], 'unless_doc': REFUSED}],
                note='a store-only register counts as done when a body or a derive reads it (a symbol outside '
                     'define-rsx-registers); a register no code reads (a NOP-like method) shows grey'),
    # RISC-V RV64: riscv-opcodes' encodings (gen/opcodes.lisp), DEFRV on the same name
    'rv64': dict(kind='cpu',
                groups=[{'def': 'defrvenc', 'files': ['gen/opcodes.lisp'], 'group': ':ext'}],
                 forms=[{'def': 'defrvenc', 'files': ['gen/opcodes.lisp']}],
                 sem=[{'def': 'defrv'}]),
    # Renesas RX: QEMU's insns.decode encodings (DEFRXENC, gen/opcodes.lisp); DEFRX and DEFRX-FBIN by :op (custom rx)
    'rx': dict(kind='cpu', custom='rx'),
    # IBM System/360, 370, ESA/390, z/Architecture: binutils' encodings (DEFS390ENC, gen/opcodes.lisp); DEFS390 by name
    's390': dict(kind='cpu',
                 groups=[{'def': 'defs390enc', 'group': ':cpu'}],
                 forms=[{'def': 'defs390enc'}],
                 sem=[{'def': 'defs390'}]),
    # Sunplus S+core (S+core3, S+core7): binutils' encodings (DEFSCOREENC, gen/opcodes.lisp); DEFSCORE and branch/cop macros
    'score': dict(kind='cpu',
                  groups=[{'def': 'defscoreenc', 'group': ':feat'}],
                  forms=[{'def': 'defscoreenc'}],
                  sem=[{'def': ['defscore', 'def-score-mv', 'def-score-br16', 'def-score-brr16', 'def-score-test16',
                                'def-s3-br16', 'def-score-br', 'def-score-brr', 'def-score-test', 'def-score-trap']},
                       {'def': 'def-score-cop-mv', 'arg': 1}, {'def': 'def-score-cop-mv', 'arg': 2},
                       {'def': 'def-score-cop-mv', 'arg': 3}, {'def': 'def-score-cop-mv', 'arg': 4},
                       {'def': 'def-score-cop-mv', 'arg': 5},
                       {'def': 'def-score-cop-mem', 'arg': 1}, {'def': 'def-score-cop-mem', 'arg': 2}]),
    # SuperH: binutils' encodings (DEFSHENC, gen/opcodes.lisp); DEFSH, DEFINE-FBINOP, DEFINE-MOVES' MOV.<s>.* and DEFINE-CRMOVES' named moves
    'sh': dict(kind='cpu',
                groups=[{'def': 'defshenc', 'group': ':in'}],
               forms=[{'def': 'defshenc'}],
               sem=[{'def': ['defsh', 'define-fbinop']},
                    {'def': 'define-moves', 'lower': True, 'prefix': ['mov.'],
                     'suffix': ['.m.atn', '.m.pdn', '.m.r0n', '.atm.n', '.pim.n', '.r0m.n', '.r0.dispm', '.dispm.r0']},
                    {'mention': True, 'skip': ['defshenc'], 'files': ['flow.lisp']}]),
    # Maxwell SM53: the Sail's encodings (gen/enc.lisp or gen/sm53-enc.lisp, DEFSM53ENC); DEFSM53 on the same name, a body of only (raise :not-described) not counted
    'sm53': dict(kind='gpu',
                 forms=[{'def': 'defsm53enc', 'files': ['gen/enc.lisp', 'gen/sm53-enc.lisp']}],
                 sem=[{'def': 'defsm53', 'refused': [['raise', ':not-described']]}],
                 note="shader instructions only: the 3D, compute, 2D and DMA classes' methods are state registers, most with no handler of their own, so not counted; a form refused only in some of its cases counts as done"),
    # Ampere SM86: the Sail's encodings (gen/enc.lisp or gen/sm86-enc.lisp, DEFSM86ENC); DEFSM86 / unified sass128-*.lisp by name, DEFSM86-ALU on BASE-<rr ri rc ir cr ur ru> and uBASE-..., a refused body not counted
    'sm86': dict(kind='gpu', custom='sm86',
                 forms=[{'def': 'defsm86enc', 'files': ['gen/enc.lisp', 'gen/sm86-enc.lisp']}],
                 sem=[{'def': 'defsm86', 'refused': [['raise', ':not-described']]},
                      {'def': 'defsm86-alu', 'prefix': ['', 'u'], 'suffix': ['-rr', '-ri', '-rc', '-ir', '-cr', '-ur', '-ru']}],
                 note="DEFSM86-ALU's forms are its table's BASE-<operands>; one it refuses at expansion (its :refused list, an operand the encoding lacks) still counts as done; a form refused only in some cases counts as done"),
    # Ada SM89: the encodings (gen/enc.lisp or gen/sm89-enc.lisp, DEFSM89ENC); DEFSM89 / unified sass128-*.lisp by name, DEFSM89-ALU as SM86's, a refused body not counted
    'sm89': dict(kind='gpu', custom='sm89',
                 forms=[{'def': 'defsm89enc', 'files': ['gen/enc.lisp', 'gen/sm89-enc.lisp']}],
                 sem=[{'def': 'defsm89', 'refused': [['raise', ':not-described']]},
                      {'def': 'defsm89-alu', 'prefix': ['', 'u'], 'suffix': ['-rr', '-ri', '-rc', '-ir', '-cr', '-ur', '-ru']}],
                 note="as sm86: DEFSM89-ALU's refused forms still count as done; a form refused only in some cases counts as done"),
    # SPARC (V8, V9): binutils' encodings (DEFSPARCENC, gen/opcodes.lisp); DEFSPARC and DEFSPARC-ALU2/MEM2/ASIA2 (-r/-i)
    'sparc': dict(kind='cpu',
                  groups=[{'def': 'defsparcenc', 'group': ':ext'}],
                  forms=[{'def': 'defsparcenc'}],
                  sem=[{'def': 'defsparc'},
                       {'def': ['defsparc-alu2', 'defsparc-mem2', 'defsparc-asia2'], 'suffix': ['-r', '-i']}]),
    # SPIR-V: the grammar's instructions (gen/insts.lisp SPV-INST) and GLSL.std.450's (gen/glsl450.lisp SPV-EXT-INST), DEFSPV and DEF-SPV-ATOMIC on the name
    'spirv': dict(kind='api',
                groups=[{'def': 'spv-inst', 'files': ['gen/insts.lisp'], 'group': 3}, {'def': 'spv-ext-inst', 'files': ['gen/glsl450.lisp'], 'arg': 2, 'group': 1}],
                  forms=[{'def': 'spv-inst', 'files': ['gen/insts.lisp'], 'lower': True},
                         {'def': 'spv-ext-inst', 'files': ['gen/glsl450.lisp'], 'arg': 2, 'lower': True}],
                  sem=[{'def': 'defspv'}, {'def': 'def-spv-atomic'}],
                  note='a GLSL.std.450 instruction is keyed by its name alone (DEFSPV (glsl Name)); the semantics '
                       'are DEFSPV only: an instruction the emitter or the shade lowering handles without one '
                       '(memory, control flow, types) shows grey'),
    # Cell SPU: DEFSPU and the plain DEFINSN of the SPU (stop, lnop); the definitions are the only table
    'spu': dict(kind='cpu', all=True,
                forms=[{'def': 'defspu'}, {'def': 'definsn', 'arg': 2, 'named': 'spu'}],
                note='no table of the SPU ISA in the repo besides the definitions: every form counted has semantics'),
    # SUBLEQ: the one instruction (DEFSUBLEQ makes it for every model)
    'subleq': dict(kind='vm', all=True,
                   forms=[{'def': 'defsubleq', 'arg': 0, 'sub': ['^defsubleq$', 'subleq']}],
                   note='one instruction'),
    # Tilera TILE-Gx and TILEPro: binutils' encodings (DEFTILEENC, gen/tilegx.lisp, gen/tilepro.lisp); DEFTILEGX/PRO and families
    'tile': dict(kind='cpu',
                 groups=[{'def': 'deftileenc', 'group': ':arch'}],
                 forms=[{'def': 'deftileenc'}],
                 sem=[{'def': _TILE_FAM}]),
    # Infineon TriCore (TC1.3-1.6.2): binutils' encodings (DEFTRICOREENC, gen/opcodes.lisp); DEFTRICORE on the same name
    'tricore': dict(kind='cpu',
                    groups=[{'def': 'deftricoreenc', 'group': ':bits'}],
                    forms=[{'def': 'deftricoreenc'}],
                    sem=[{'def': 'deftricore'}, {'def': 'def-tc-cache-nops', 'heads': True}]),
    # SGX543 USSE: DEFUSSE per encoding, DEFNMAD (V32NMAD-/V16NMAD- pairs), DEFVCOMP, DEFVBW; a doc "refused" (i8mad2) has none
    'usse': dict(kind='gpu',
                 forms=[{'def': 'defusse'}, {'def': 'defnmad', 'prefix': ['v32nmad-', 'v16nmad-']},
                        {'def': ['defvcomp', 'defvbw']}],
                 sem=[{'def': 'defusse', 'unless_doc': REFUSED},
                      {'def': 'defnmad', 'prefix': ['v32nmad-', 'v16nmad-']}, {'def': ['defvcomp', 'defvbw']}]),
    # NEC V810 (Virtual Boy): binutils' encodings (DEFV810ENC, gen/opcodes.lisp); DEFV810 and DEFV810-BCOND by name
    'v810': dict(kind='cpu',
                 groups=[{'def': 'defv810enc', 'group': ':ext'}],
                 forms=[{'def': 'defv810enc'}],
                 sem=[{'def': ['defv810', 'defv810-bcond']}]),
    # VAX: binutils' opcodes (DEFVAXENC, gen/opcodes.lisp); DEFVAX and its family macros by name, the ~A format families (custom vax)
    'vax': dict(kind='cpu', custom='vax',
                note='the format-string families (DEF-INT-FAMILY, DEF-FLOAT-FAMILY, DEF-FLOAT-OP) are expanded by the custom measure',
                forms=[{'def': 'defvaxenc'}],
                sem=[{'def': ['defvax', 'def-bcc', 'def-acb', 'def-case', 'def-cvt', 'def-cvt-float', 'def-cvt-from-int',
                              'def-cvt-to-int', 'def-emod', 'def-poly', 'def-ext', 'def-cmpv', 'def-ff', 'def-bb',
                              'def-locate', 'def-scan', 'def-probe', 'def-chm']}]),
    # Vulkan: the registry's commands (gen/cmds.lisp VK-COMMAND, from vk.xml; aliases not counted); DEFVK, DEFINSN VK and the
    # rows of DEFINE-VK-TRANSFERS on the same name, case folded. Extension commands (gen/providers.lisp) are apart
    'vk': dict(kind='api',
               forms=[{'def': 'vk-command', 'files': ['gen/cmds.lisp'], 'lower': True}],
               sem=[{'def': 'defvk', 'lower': True},
                    {'def': 'definsn', 'args': {1: ['vk']}, 'arg': 2, 'lower': True},
                    {'def': 'define-vk-transfers', 'heads': True, 'lower': True}],
               counted='core',
               apart=[dict(key='ext', label='extension commands', custom='vk_extensions')],
               note='counted: the commands of the core versions; extension commands of every vendor are shown apart'),
    # Voodoo: the registers of the SST-1 and Voodoo2 specifications (gen/sst1.lisp, gen/voodoo2.lisp, VD-REGISTER-TABLE rows), one form each; DEFVD / DEFVD-TMU by name
    'voodoo': dict(kind='gpu',
                   forms=[{'def': 'vd-register-table', 'files': ['gen/*.lisp'], 'arg': 2, 'rest': True, 'first': True, 'lower': True}],
                   sem=[{'def': ['defvd', 'defvd-tmu']}],
                   note="the vertex, start, gradient and fogTable registers are decoded by address range in vd-write, not by a DEFVD, so they show grey; a register that is only stored has no DEFVD either"),
    # PS2 VU micro mode: upper and lower instructions (DEFUPPER, DEFLOWER), each with its body
    'vu': dict(kind='dsp',
               forms=[{'def': 'defupper', 'prefix': ['upper:']}, {'def': 'deflower', 'prefix': ['lower:']}],
               sem=[{'def': 'defupper', 'prefix': ['upper:'], 'unless_doc': REFUSED},
                    {'def': 'deflower', 'prefix': ['lower:'], 'unless_doc': REFUSED}],
               note='the definitions are their own table'),
    # WebAssembly: gen/opcodes.lisp's DEFWASM rows verified against flow/number/memory/object/simd dispatch (custom wasm)
    'wasm': dict(kind='vm', custom='wasm'),
    # x86-64: the SDM's forms (DEFX86, generated and by hand) and the rows gen/unread.lisp's *X86-UNREAD* lists; a form with (:unread ...) or (:absent ...), or an unread row, has none (custom x86)
    'x86': dict(kind='cpu', custom='x86',
                forms=[{'def': 'defx86'}],
                sem=[{'def': 'defx86', 'without': [':unread', ':absent']}]),
    # Xtensa LX: DEFXT and its family macros, DEFSR's RSR/WSR/XSR, DEFREFUSED's rows; refused rows and
    # :undescribed special registers have no semantics
    'xtensa': dict(kind='cpu',
                   forms=[{'def': ['defxt', 'defnop', 'defrfw', 'defbranch', 'defbranchz', 'defloop', 'defcalln',
                                   'defcallxn']},
                          {'def': 'defsr', 'prefix': ['rsr.', 'wsr.', 'xsr.']},
                          {'def': 'defrefused', 'arg': 2, 'rest': True, 'col': 0}],
                   sem=[{'def': ['defxt', 'defnop', 'defrfw', 'defbranch', 'defbranchz', 'defloop', 'defcalln',
                                 'defcallxn']},
                        {'def': 'defsr', 'prefix': ['rsr.', 'wsr.', 'xsr.'], 'plist': {':undescribed': None}}],
                   note='the definitions are most of the table; the indexed registers (DEFSR-LEVELS) and MAC16 '
                        '(DEF-MAC16) are made by loops and not counted; a DEFSR with :rsr/:wsr/:xsr nil counts all three'),
    # Z80: opcode pages discovered from Z80-STEP's prefix dispatch and evaluated through exec.lisp's decoders (custom z80)
    'z80': dict(kind='cpu', custom='z80',
                note='counted from exec.lisp\'s orthogonal decoders (unprefixed, CB, DD CB, FD CB and defined ED opcodes); unallocated ED NOPs are excluded'),
}

# The machines' components: one cell each, the same list for every machine (about.html). A component
# is there when one test holds, on the machine's machine.cmake and the Lisp of its directory and of the
# areas (sys/..., dev/...) the machine.cmake names:
#   cmake        a variable that the machine.cmake sets to something
#   guest_kinds  a guest ISA (XSPE_GUESTS) of that kind in ISAS
#   calls        a call to that function, or to one whose name starts so (a prefix ends in '-')
#   defines      a function of that name defined (DEFUN, DEFMACRO)
#   areas        that area named
#   paths        a file there of that path (globs relative to src/sys)
COMPONENTS = [
    # the main CPU: a CPU model or a recompiled guest named, or a guest ISA that runs programs
    dict(key='cpu', label='CPU', cmake=['XSPE_MACHINE_CPU', 'XSPE_MACHINE_REC'], guest_kinds=['cpu', 'vm', 'dsp']),
    # the picture: a GPU ISA as a guest, or frames given to the presenter (present.lisp, picture.lisp, layerrows.lisp)
    dict(key='video', label='GPU / video', guest_kinds=['gpu'],
         calls=['present', 'present-', 'picture-', 'gfx-', 'define-layer-rows', 'deflayers']),
    # sound: the core audio state (audio.lisp, audout.lisp) or a sound chip of src/dev
    dict(key='audio', label='audio', calls=['aud-', 'audio-', 'defaudbank'],
         areas=['dev/psg', 'dev/spu', 'dev/spu2', 'dev/opl', 'dev/sb16', 'dev/gus']),
    # the controllers: the abstract input state (src/lib/hid*.lisp) or the host's pads
    dict(key='input', label='input', calls=['hid-', 'defhid-pad', 'host-pad-']),
    # a disc or a file system: ISO 9660 or XDVDFS read, the guest's files on the host's, a block device of src/dev, a file system area
    dict(key='storage', label='storage', calls=['iso-', 'xdvdfs-', 'host-fs-'],
         areas=['dev/blk', 'dev/ata', 'dev/ahci', 'dev/nvme', 'dev/sdcard', 'dev/sdhci', 'dev/pflash'],
         paths=['*/fs/*.lisp', '*/fs.lisp', '*/*/fs.lisp', '*/fs*.lisp']),
    # the program's loader: the machine boots an image (src/run/machine.lisp's MACHINE-BOOT or DEFINE-MACHINE-ENTRY)
    dict(key='loader', label='loader', defines=['machine-boot'], calls=['define-machine-entry']),
    # the system software: HLE or service areas (cmake/switch.cmake)
    dict(key='os', label='OS / HLE', cmake=['XSPE_MACHINE_HLE_AREAS', 'XSPE_MACHINE_SERVICE_AREAS']),
]

# The known OS functions: per OS or machine, the committed tables that list them (the
# universe, never the implementations) and the definitions that implement an entry. A table pick:
#   kind def       (DEF ... KEY ...): KEY the argument ARG; link: the plist key whose value an
#                  implementation names (the hooks' :handler), else the key itself
#   kind commands  (DEF "Interface" ... :commands ((id symbol "Name" ...) ...)): one entry per command
#   kind quoted    (defparameter VAR '((... KEY ...) ...)): KEY the element ITEM of each
# An implementation pick: kind def (the name argument ARG), service ((defservice prefix "Interface"
# (command ...) ...)), iface-cmd ((DEF "Interface" command-or-id ...)). Owners select OS packages or machines.
# A system with no committed table has no entry: machines.html lists them (xspe's docs/todo.md, "Progress map", says why).
_ORBIS_HLE = ['orbis', 'ps4', 'ps5']

FUNCTIONS = {
    'horizon': [
        # Horizon's SVCs (tools/svcgen from ScarletNX's hos.svc); DEFSVC answers one
        dict(name='SVCs',
             table=dict(def_='defsvc-decl', owners=['horizon'], arg=2, fixed='SVCs'),
             impl=[dict(def_='defsvc', owners=['horizon'], arg=1)]),
        # Modern Horizon IPC commands (DEFIPC-COMMAND in the Horizon service package: impl vs stub vs unimpl)
        dict(name='IPC commands',
             table=dict(kind='ipc-cmd', def_='defipc-command', owners=['horizon']),
             impl=[]),
        # Legacy Horizon generated IPC table (kept for older commits in history.py)
        dict(name='IPC commands',
             table=dict(kind='commands', def_='defipc-interface', owners=['horizon']),
             impl=[dict(kind='service', def_='defservice', owners=['horizon'])]),
        # Modern Horizon / NX / Ounce SDK hooks (DEFHOOK in horizon/nn, nx, ounce: impl vs stub)
        dict(name='SDK hooks',
             table=dict(kind='hook-cmd', def_='defhook',
                        owners=['horizon', 'nx', 'ounce']),
             impl=[]),
        # Legacy Horizon nn hooks table (kept for older commits in history.py)
        dict(name='nn hooks',
             table=dict(def_='defhook-decl', owners=['horizon'], arg=1, link=':handler',
                        group=':family'),
             impl=[dict(def_='defhook', owners=['horizon', 'nx', 'ounce'], arg=1)]),
    ],
    'vita': [
        # the Vita's functions by NID (tools/vnidgen from ScarletNX's Vita .hook files); DEFVHLE by name answers one
        dict(name='NIDs',
             table=dict(def_='defvnid', owners=['vita'], arg=2, group=3),
             impl=[dict(def_='defvhle', owners=['vita'], arg=1),
                   dict(def_='defvhle-nid', owners=['vita'], arg=2),
                   dict(kind='strings', args='rest', owners=['vita'],
                        def_=['define-gxm-setters', 'define-texture-setters'])],
             # a todo, or a constant answered without doing the work
             stub_impl=[dict(kind='strings', args='rest', owners=['vita'], def_='defvhle-todo'),
                        dict(kind='strings', args='rest', start=2, owners=['vita'],
                             def_=['defvhle-const', 'defvhle-answer'])]),
    ],
    'xbox': [
        # the kernel's exports by ordinal (tools/xkgen from nxdk's xboxkrnl.exe.def); DEFKERNEL or DEFKDATA answers one
        dict(name='kernel exports',
             table=dict(kind='quoted', var='*kernel-exports*', item=1, owners=['xbox'],
                        group='prefix'),
             impl=[dict(def_=['defkernel', 'defkdata'], owners=['xbox'], arg=1)]),
    ],
    'ctr': [
        # Modern 3DS IPC commands (DEFCTR-COMMAND / DEFCTR-RAW-COMMAND in src/sys/ctr/service/**/*.lisp)
        dict(name='IPC commands',
             table=dict(kind='ipc-cmd', def_=['defctr-command', 'defctr-raw-command'],
                        owners=['ctr']),
             impl=[]),
        # Legacy 3DS generated IPC table (kept for older commits in history.py)
        dict(name='IPC commands',
             table=dict(kind='commands', def_='defctr-interface', owners=['ctr']),
             impl=[dict(kind='iface-cmd', def_=['defctr-service', 'defctr-command'], owners=['ctr'])]),
    ],
    'orbis': [
        # the PS4's and PS5's library functions by NID (tools/onidgen from AnyPS5's and KytyPS5's tables);
        # DEFHLE-TODO counts explicitly as stub/unverified (not silently hidden).
        dict(name='NIDs',
             table=dict(kind='library', def_='deforbis-library', owners=['orbis']),
             impl=[dict(kind='strings', nid=True, args=2, owners=_ORBIS_HLE,
                        def_=['defhle', 'defhle-fp', 'defhle-object', 'define-cdlg-init']),
                   dict(kind='strings', nid=True, args=1, owners=_ORBIS_HLE,
                        def_=['defpthread', 'defposix', 'define-pad-call', 'define-user-setting', 'define-json-refer']),
                   dict(kind='strings', nid=True, args=[1, 2], owners=_ORBIS_HLE, def_=['defattr-set', 'defattr-get']),
                   dict(kind='strings', nid=True, args='rest', owners=_ORBIS_HLE, def_=['defpthread-ok'])],
             stub_impl=[dict(kind='strings', nid=True, args='rest', start=2, owners=_ORBIS_HLE, def_=['defhle-todo', 'defhle-stub'])]),
    ],
    'ps3': [
        # the PRX modules' functions (tools/p3fngen from RPCS3's module tables); a DEFHLE of the name answers one
        dict(name='PRX functions',
             table=dict(kind='module', def_='defps3-module', owners=['ps3']),
             impl=[dict(kind='strings', args=2, def_='defhle', owners=['ps3'])],
             stub_impl=[dict(kind='strings', args=2, def_=['defhle-todo', 'defhle-stub'], owners=['ps3'])]),
        # LV2's system calls by number (the same); a DEFLV2 of the name answers one
        dict(name='LV2 syscalls',
             table=dict(kind='numbered', def_='defps3-syscalls', owners=['ps3'], fixed='LV2 syscalls'),
             # (deflv2 NUMBER "name" ...), or (deflv2 "name" ...) for a call src/os/lv2/svc.lisp declares
             impl=[dict(kind='strings', args=[1, 2], def_='deflv2', owners=['ps3'])]),
    ],
}
