#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/progress on small fixture trees (tests/check-progress.sh): the reader, the picks, the machines'
components and function tables, the treemap, the SVGs, the history's cache and the pages' size. Prints OK,
or each case that differs."""

import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True   # no __pycache__ in tools/
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import history   # noqa: E402
import machines  # noqa: E402
import pages     # noqa: E402
import render    # noqa: E402
import rules     # noqa: E402
import scan      # noqa: E402
import sexp      # noqa: E402
import treemap   # noqa: E402

bad = 0


def check(name, got, want):
    global bad
    if got != want:
        bad += 1
        print('FAIL %s: got %r, want %r' % (name, got, want))


def tree(files):
    root = tempfile.mkdtemp(prefix='xspe-progress-test-')
    for path, text in files.items():
        p = os.path.join(root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w') as f:
            f.write(text)
    return root


# ---- the reader
forms = sexp.read('''; a comment
#| a block #| nested |# comment |#
(defx Foo "a (string" #\\( #\\Space 'q `(a ,b ,@c) #'f #+ctil (only) #-ctil (other) |Bar Baz|)
(open''')
check('reader forms', len(forms), 2)
f = forms[0]
check('reader symbol case', f[1], 'foo')
check('reader string', (f[2], isinstance(f[2], sexp.Str)), ('a (string', True))
check('reader quote', f[5], ['quote', 'q'])
check('reader quasi', f[6], ['quasi', ['a', ['unquote', 'b'], ['splice', 'c']]])
check('reader function', f[7], ['function', 'f'])
check('reader features keep both', f[8:10], [['only'], ['other']])
check('reader bars', f[10], 'Bar Baz')
check('reader open form closed', forms[1], ['open'])
check('reader package prefix', sexp.symbol('core:reg'), 'reg')

# ---- the picks of an ISA: a table in gen/, semantics by name, a file files.cmake does not load
root = tree({
    'src/isa/toy/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/gen/enc.lisp\n'
                               '    ${CMAKE_CURRENT_LIST_DIR}/sem.lisp ${CMAKE_CURRENT_LIST_DIR}/model/${M}.lisp)\n',
    'src/isa/toy/gen/enc.lisp': '(deftoyenc add "0") (deftoyenc sub "1") (deftoyenc mul-32 "2") (deftoyenc mul-64 "3")\n'
                                '(deftoyenc div "4") (deftoyenc nop "5") (deftoyenc halt "6")\n',
    'src/isa/toy/sem.lisp': '(deftoy add (:doc "add") (set-reg gpr 0 1))\n'
                            '(deftoy sub (:unread "not read"))\n'
                            '(deftoyw mul (w) (* w 2))\n'
                            '(deftoy div (raise :not-described))\n'
                            '(defmacro deftoyw (n) `(deftoy ,n))\n'
                            '(defun step () (case op (nop 0)))\n',
    'src/isa/toy/model/one.lisp': '(deftoy halt (stop))\n',
    'src/isa/toy/gen/stubs.lisp': '(deftoy sub (todo))\n',
})
t = scan.Tree(root)
rule = {'forms': [{'def': 'deftoyenc', 'files': ['gen/enc.lisp']}],
        'sem': [{'def': 'deftoy', 'without': [':unread'], 'refused': [['raise', ':not-described']]},
                {'def': 'deftoyw', 'suffix': ['-32', '-64']},
                {'mention': True, 'files': ['sem.lisp'], 'skip': ['deftoy', 'deftoyw', 'defmacro']}]}
m = scan.measure_isa(t, 'toy', rule)
check('isa forms in table order', m['forms'], ['add', 'sub', 'mul-32', 'mul-64', 'div', 'nop', 'halt'])
check('isa done', sorted(m['done']), ['add', 'halt', 'mul-32', 'mul-64', 'nop'])
check('isa loaded files', sorted(t.loaded('src/isa/toy')), ['gen/enc.lisp', 'model/*.lisp', 'sem.lisp'])
check('isa one file: one group', set(m['groups'].values()), {''})
g = scan.measure_isa(t, 'toy', dict(rule, groups=[{'def': 'deftoyenc', 'files': ['gen/enc.lisp'], 'group': 2,
                                                    'group_re': '^([0-3])'}]))
check('isa groups by argument', [g['groups'][f] for f in g['forms']], ['0', '1', '2', '3', '', '', ''])
m = scan.measure_isa(t, 'toy', {'forms': [{'def': 'deftoy'}], 'all': True})
check('isa all: a template name is no form', sorted(m['forms']), ['add', 'div', 'halt', 'sub'])
rows = tree({'src/isa/tab/files.cmake': '',
             'src/isa/tab/ops.lisp': "(defparameter *optab* '((0 nop 1) (1 push 2) (2 pop 1)))\n"
                                     '(tabops x (a 1) (b 2))\n(defop "LOAD_~D" (0 1 2) (load))\n'})
t2 = scan.Tree(rows)
check('pick named col', scan.pick(t2, 'src/isa/tab', {'def': 'defparameter', 'named': '*optab*', 'arg': 2,
                                                      'col': 1}), ['nop', 'push', 'pop'])
check('pick rest col', scan.pick(t2, 'src/isa/tab', {'def': 'tabops', 'arg': 2, 'rest': True, 'col': 0}), ['a', 'b'])
check('pick pattern', scan.pick(t2, 'src/isa/tab', {'def': 'defop', 'pattern': True}),
      ['load_0', 'load_1', 'load_2'])
shutil.rmtree(rows)
shutil.rmtree(root)

# ---- custom measures: agx (direct + alias inheritance) and r700 (executor dispatch)
agx_root = tree({
    'src/isa/agx/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/gen/isa.lisp '
                               '${CMAKE_CURRENT_LIST_DIR}/exec.lisp)\n',
    'src/isa/agx/gen/isa.lisp':
        '(defagx-insn "imadd" :group "imadd" :lengths (8) :exact (#x3F . #x1E))\n'
        '(defagx-insn "imul" :alias t :lengths (8) :exact (#xFF . #x1E))\n'
        '(defagx-insn "fadd" :group "f32" :lengths (8) :exact (#x3F . #x2A))\n'
        '(defagx-insn "falias" :alias t :lengths (8) :exact (#xFF . #x2A))\n',
    'src/isa/agx/exec.lisp': '(defagxsem "imadd" :lane (dst 0 0))\n',
})
am = scan.measure_isa(scan.Tree(agx_root), 'agx', rules.ISAS['agx'])
check('agx forms', am['forms'], ['imadd', 'imul', 'fadd', 'falias'])
check('agx done', sorted(am['done']), ['imadd', 'imul'])
shutil.rmtree(agx_root)

r7_root = tree({
    'src/isa/r700/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/gen/enc.lisp '
                                '${CMAKE_CURRENT_LIST_DIR}/alu.lisp ${CMAKE_CURRENT_LIST_DIR}/cf.lisp '
                                '${CMAKE_CURRENT_LIST_DIR}/fetch.lisp)\n',
    'src/isa/r700/gen/enc.lisp':
        '(defr7enum alu_word1_op2_v2 (alu_inst) 0 op2_inst_add "add")\n'
        '(defr7enum alu_word1_op2_v2 (alu_inst) 7 op2_inst_frexp_64 "64")\n'
        '(defr7enum alu_word1_op2_v2 (alu_inst) 80 op2_inst_dot4 "dot4")\n'
        '(defr7enum alu_word1_op3 (alu_inst) 16 op3_inst_muladd "mad")\n'
        '(defr7enum alu_word1_op3 (alu_inst) 8 op3_inst_muladd_64 "mad64")\n'
        '(defr7enum cf_word1 (cf_inst) 0 cf_inst_nop "nop")\n'
        '(defr7enum cf_alu_word1 (cf_inst) 8 cf_inst_alu "alu")\n'
        '(defr7enum cf_alloc_export_word1 (cf_inst) 39 cf_inst_export "exp")\n'
        '(defr7enum vtx_word0 (vtx_inst) 0 vtx_inst_fetch "vtx")\n'
        '(defr7enum tex_word0 (tex_inst) 5 tex_inst_get_number_of_samples "ns")\n'
        '(defr7enum tex_word0 (tex_inst) 16 tex_inst_sample "smp")\n'
        '(defr7enum mem_rd_word0 (mem_op) 0 mem_op_rd_scratch "scr")\n',
    'src/isa/r700/alu.lisp':
        '(defun r700-eval-op2-scalar (inst) (case inst (0 1) (t 0)))\n'
        '(defun r700-alu-reduction-p (inst) (case inst ((80) 1) (t 0)))\n'
        '(defun r700-eval-op3-scalar (inst) (case inst (16 1) (t 0)))\n',
    'src/isa/r700/cf.lisp':
        '(defun r700-step (st) (cond ((= kind 1) (r700-exec-alu-clause st)) '
        '((= kind 2) (case cf-inst ((39) 1) (t 0))) (t (case cf-inst (0 nil) (t 0)))))\n',
    'src/isa/r700/fetch.lisp':
        '(defun r700-exec-vtx-clause (st) (case vinst (0 1) (t 0)))\n'
        '(defun r700-exec-tex-clause (st) (cond ((and (>= tinst 16) (<= tinst 31)) 1) (t (r700-refuse st))))\n'
        '(defun r700-exec-mem-op (st) (cond ((= mem-op 0) 1) (t (r700-refuse st))))\n',
})
rm = scan.measure_isa(scan.Tree(r7_root), 'r700', rules.ISAS['r700'])
check('r700 done', sorted(rm['done']),
      ['cf_inst_alu', 'cf_inst_export', 'cf_inst_nop', 'mem_op_rd_scratch',
       'op2_inst_add', 'op2_inst_dot4', 'op3_inst_muladd', 'tex_inst_sample', 'vtx_inst_fetch'])
check('r700 remaining', [f for f in rm['forms'] if f not in rm['done']],
      ['op2_inst_frexp_64', 'op3_inst_muladd_64', 'tex_inst_get_number_of_samples'])
shutil.rmtree(r7_root)

# ---- custom measures: z80, gx, nds2d
z80_root = tree({
    'src/isa/z80/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/sem.lisp '
                               '${CMAKE_CURRENT_LIST_DIR}/exec.lisp)\n',
    'src/isa/z80/sem.lisp':
        '(defun z80-alu (cpu op v) (case op (0 1) (1 1) (2 1) (3 1) (4 1) (5 1) (6 1) (t 1)))\n'
        '(defun z80-rot (cpu op v) (case op (0 1) (1 1) (2 1) (3 1) (4 1) (5 1) (6 1) (t 1)))\n',
    'src/isa/z80/exec.lisp':
        '(defun z80-exec-cb (cpu idx)\n'
        '  (let ((x (ash op -6)) (y (logand (ash op -3) 7)))\n'
        '    (if (> idx 0)\n'
        '        (case x (0 (z80-rot cpu y 0)) (1 (z80-bit cpu y 0 0)) (2 (setq r 1)) (t (setq r 2)))\n'
        '        (case x (0 (z80-rot cpu y 0)) (1 (z80-bit cpu y 0 0)) (2 (setq r 1)) (t (setq r 2))))))\n'
        '(defun z80-exec-ed (cpu)\n'
        '  (let* ((x (ash op -6)) (y (logand (ash op -3) 7)) (z (logand op 7)))\n'
        '    (cond ((= x 1)\n'
        '           (case z (0 (setq a 1)) (4 (raise :not-described)) (t (z80-add-cycles cpu 8))))\n'
        '          (t (z80-add-cycles cpu 8)))))\n'
        '(defun z80-exec-main (cpu op idx prev-q)\n'
        '  (let ((x (ash op -6)) (y (logand (ash op -3) 7)) (z (logand op 7)))\n'
        '    (case x\n'
        '      (0 (if (and (= y 0) (= z 0)) (z80-add-cycles cpu 4) (setq a 1)))\n'
        '      (1 (if (and (= y 6) (= z 6)) (raise :not-described) (setq a 2)))\n'
        '      (2 (z80-alu cpu y 0))\n'
        '      (t (setq a 3)))))\n'
        '(defun z80-step (cpu)\n'
        '  (let ((idx 0) (op 0))\n'
        '    (loop (cond ((= op #xDD) (setq idx 1)) ((= op #xFD) (setq idx 2)) (t (return))))\n'
        '    (cond ((= op #xED) (z80-exec-ed cpu))\n'
        '          ((= op #xCB) (z80-exec-cb cpu idx))\n'
        '          (t (z80-exec-main cpu op idx 0)))))\n',
})
zm = scan.measure_isa(scan.Tree(z80_root), 'z80', rules.ISAS['z80'])
check('z80 total', len(zm['forms']), 252 + 256 * 3 + 16)
check('z80 done', len(zm['done']), 251 + 256 * 3 + 8)
check('z80 main halt refused', 'op-76' in zm['forms'] and 'op-76' not in zm['done'], True)
check('z80 ed refused', sorted(f for f in zm['forms'] if f.startswith('ed-') and f not in zm['done']),
      ['ed-44', 'ed-4c', 'ed-54', 'ed-5c', 'ed-64', 'ed-6c', 'ed-74', 'ed-7c'])
check('z80 groups', sorted(set(zm['groups'].values())), ['cb', 'ddcb', 'ed', 'fdcb', 'main'])
shutil.rmtree(z80_root)

gx_root = tree({
    'src/isa/gx/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/cmd.lisp)\n',
    'src/isa/gx/cmd.lisp':
        '(defun bp-write (g w)\n'
        '  (cond ((= reg #xFE) (setf (fl-bp-mask g) v))\n'
        '        ((and (>= reg #xE0) (<= reg #xE1) (logbitp 23 v)) (setf (aref k 0) v))\n'
        '        (t (case reg (#x45 (incf f)) (#x52 (gx-copy g)) (t nil)))))\n'
        '(defun assemble (g prim n)\n'
        '  (case prim ((#x80 #x88) (draw)) (#x90 (draw)) (t nil)))\n'
        '(defun command (g)\n'
        '  (cond ((= op #x08) (cp-wr)) ((= op #x61) (bp-write g 0))\n'
        '        (t (when (>= op #x98) (gx-gap g +gap-primitive+)))))\n'
        '(defun gx-fifo-byte (g b)\n'
        '  (let ((need (cond ((= b #x08) 5) ((= b #x61) 4) ((and (>= b #x80) (< b #xA0)) 2)\n'
        '                    ((= b #x00) 0) (t (gx-gap g +gap-opcode+) 0)))) need))\n',
})
gm = scan.measure_isa(scan.Tree(gx_root), 'gx', rules.ISAS['gx'])
check('gx total', len(gm['forms']), 3 + 32 + 5)
check('gx done', len(gm['done']), 3 + 24 + 5)
check('gx todo draws', sorted(f for f in gm['forms'] if f not in gm['done']),
      ['draw-%02x' % x for x in range(0x98, 0xA0)])
check('gx groups', sorted(set(gm['groups'].values())), ['bp', 'cmd', 'draw'])
shutil.rmtree(gx_root)

nds_root = tree({
    'src/isa/nds2d/files.cmake': 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/state.lisp '
                                 '${CMAKE_CURRENT_LIST_DIR}/line.lisp)\n',
    'src/isa/nds2d/state.lisp':
        '(defstruct (e2d (:conc-name e2d-)) (regs (make-array 112)))\n'
        '(defun e2d-dispcnt (e) (reg32 e #x00))\n'
        '(defun bgcnt (e bg) (reg16 e (+ 8 (* 2 bg))))\n'
        '(defun e2d-io-write (e w addr v) (if (= addr #x68) (fifo v) nil))\n'
        '(defun e2d-io-read (e w a) (or (< a 4) (and (>= a 8) (< a #x10)) (and (>= a #x50) (< a #x52))))\n',
    'src/isa/nds2d/line.lisp':
        '(defun bg-rot (e bg) (let* ((k (- bg 2))) (reg16 e (+ #x20 (* 16 k)))))\n'
        '(defun bg-line (e bg mode)\n'
        '  (cond ((or (< bg 2) (= mode 0)) (bgcnt e bg)) (t (bg-rot e bg))))\n'
        '(defun compose (e) (dotimes (n 4) (bg-line e n 1)) (reg16 e #x4C))\n',
})
nm = scan.measure_isa(scan.Tree(nds_root), 'nds2d', rules.ISAS['nds2d'])
check('nds2d forms', nm['forms'],
      ['reg-00', 'reg-08', 'reg-0a', 'reg-0c', 'reg-0e', 'reg-20', 'reg-30', 'reg-4c', 'reg-50', 'reg-68'])
check('nds2d unread grey', [f for f in nm['forms'] if f not in nm['done']], ['reg-50'])
shutil.rmtree(nds_root)

# ---- cdc48 (48-bit + 24-bit defc48-24) and new custom ISA measures (arc, bpf, dex, ez80, hppa, mn10300, ns32k, rx, wasm)
c48_root = tree({
    'src/isa/cdc48/files.cmake': '',
    'src/isa/cdc48/ops.lisp': '(c48ops :all (lda #o12 0) (hlt #o00 0) (gap #o77 0))\n',
    'src/isa/cdc48/sem.lisp': '(defc48 lda (nop))\n',
    'src/isa/cdc48/sem24.lisp': '(defc48-24 hlt (stop))\n',
})
cm = scan.measure_isa(scan.Tree(c48_root), 'cdc48', rules.ISAS['cdc48'])
check('cdc48 done', sorted(cm['done']), ['hlt', 'lda'])
check('cdc48 grey', [f for f in cm['forms'] if f not in cm['done']], ['gap'])
shutil.rmtree(c48_root)

arc_root = tree({
    'src/isa/arc/files.cmake': '',
    'src/isa/arc/gen/opcodes.lisp':
        '(defarcenc add-rr arc32 "0" :bin "add")\n'
        '(defarcenc adc-rr arc32 "1" :bin "adc")\n'
        '(defarcenc bad-rr arc16 "2" :bin "bogus")\n',
    'src/isa/arc/defarc.lisp':
        '(defun arc-emit-body (bin ops flg fix)\n'
        '  (cond ((member bin \'("add" "add_s") :test #\'string=) \'(ok))\n'
        '        ((string= bin "adc") \'(ok))\n'
        '        (t (error "unhandled ~S" bin))))\n',
})
am = scan.measure_isa(scan.Tree(arc_root), 'arc', rules.ISAS['arc'])
check('arc done', sorted(am['done']), ['adc-rr', 'add-rr'])
check('arc grey', [f for f in am['forms'] if f not in am['done']], ['bad-rr'])
shutil.rmtree(arc_root)

ez_root = tree({
    'src/isa/ez80/files.cmake': '',
    'src/isa/ez80/gen/opcodes.lisp':
        '(defez80op #x00 nop ())\n(defez80cb #x01 rlc ((c)))\n(defez80ed #x77 bogus ())\n',
    'src/isa/ez80/sem.lisp': '(defez80sem nop (ops) nil)\n(defez80sem rlc (ops) nil)\n',
})
em = scan.measure_isa(scan.Tree(ez_root), 'ez80', rules.ISAS['ez80'])
check('ez80 done', sorted(em['done']), ['cb-01', 'op-00'])
check('ez80 grey', [f for f in em['forms'] if f not in em['done']], ['ed-77'])
shutil.rmtree(ez_root)

op_root = tree({
    'src/isa/hppa/files.cmake': '',
    'src/isa/hppa/gen/opcodes.lisp':
        '(defhppaenc add-a "0" :op :add)\n(defhppaenc fadd-s "1" :op :fadd_f)\n(defhppaenc gap-a "2" :op :gap)\n',
    'src/isa/hppa/alu.lisp': '(defhppa add (:doc "Add") nil)\n(defhppa-fbin-f fadd_f fadd "FAdd")\n',
    'src/isa/rx/files.cmake': '',
    'src/isa/rx/gen/opcodes.lisp':
        '(defrxenc add-0 "0" :op :add)\n(defrxenc fadd-m "1" :op :fadd_mr)\n(defrxenc gap-0 "2" :op :gap)\n',
    'src/isa/rx/alu.lisp': '(defrx add (:doc "Add") nil)\n(defrx-fbin fadd_ir fadd_mr fadd "FAdd")\n',
    'src/isa/mn10300/files.cmake': '',
    'src/isa/mn10300/gen/opcodes.lisp':
        '(defmnenc mov.0 "0" :op :mov :mach :base)\n(defmnenc beq.0 "1" :op :beq :mach :base)\n'
        '(defmnenc par.0 "2" :op :add_mov :mach :am33)\n(defmnenc gap.0 "3" :op :gap :mach :base)\n',
    'src/isa/mn10300/alu.lisp':
        '(defmn-family mov mn-build-mov)\n'
        '(defmacro define-mn-int-branches () (let ((bpairs \'((beq 8)))) bpairs))\n'
        '(define-mn-int-branches)\n(define-mn-parallel-insns)\n',
    'src/isa/ns32k/files.cmake': '',
    'src/isa/ns32k/gen/opcodes.lisp':
        '(defns32kenc addb "0")\n(defns32kenc beq "1")\n(defns32kenc seqw "2")\n(defns32kenc gap "3")\n',
    'src/isa/ns32k/alu.lisp':
        '(def-ns32k-bwd add (sz) nil)\n(def-ns32k-branches)\n(def-ns32k-scc-all)\n',
})
opt = scan.Tree(op_root)
hm = scan.measure_isa(opt, 'hppa', rules.ISAS['hppa'])
check('hppa done/grey', (sorted(hm['done']), [f for f in hm['forms'] if f not in hm['done']]),
      (['add-a', 'fadd-s'], ['gap-a']))
rm = scan.measure_isa(opt, 'rx', rules.ISAS['rx'])
check('rx done/grey', (sorted(rm['done']), [f for f in rm['forms'] if f not in rm['done']]),
      (['add-0', 'fadd-m'], ['gap-0']))
mnm = scan.measure_isa(opt, 'mn10300', rules.ISAS['mn10300'])
check('mn10300 done/grey', (sorted(mnm['done']), [f for f in mnm['forms'] if f not in mnm['done']]),
      (['beq.0', 'mov.0', 'par.0'], ['gap.0']))
nsm = scan.measure_isa(opt, 'ns32k', rules.ISAS['ns32k'])
check('ns32k done/grey', (sorted(nsm['done']), [f for f in nsm['forms'] if f not in nsm['done']]),
      (['addb', 'beq', 'seqw'], ['gap']))
shutil.rmtree(op_root)

vm_root = tree({
    'src/isa/bpf/files.cmake': '',
    'src/isa/bpf/gen/opcodes.lisp':
        '(defbpf cbpf st (:st) "0")\n(defbpf ebpf add (:alu64 :add :x) "1")\n(defbpf ebpf bad (:alu64 :bogus :x) "2")\n',
    'src/isa/bpf/alu.lisp': '(defun bpf-math (op w mode classic) (ecase op (:add 1)))\n'
                            '(defun bpf-width (kind) (ecase kind (:w 32)))\n'
                            '(defun cbpf-memory (class kind mode) nil)\n'
                            '(defun cbpf-effect (key) (ecase class ((:st) 1)))\n'
                            '(defun ebpf-effect (key) (ecase class ((:alu64) 1)))\n',
    'src/isa/dex/files.cmake': '',
    'src/isa/dex/gen/opcodes.lisp':
        '(defdex "nop" #x00 :10x :none (:nop) "0")\n'
        '(defdex "add-int" #x90 :23x :none (:add :int) "1")\n'
        '(defdex "bogus" #xff :10x :none (:bogus :int) "2")\n',
    'src/isa/dex/flow.lisp': '(defun dex-body (key fmt ref) (case op (:nop 1) (t (dex-number key fmt))))\n'
                             '(defun dex-number (key fmt) (dex-integer op 32))\n'
                             '(defun dex-integer (op w) (ecase op (:add 1)))\n',
    'src/isa/wasm/files.cmake': '',
    'src/isa/wasm/gen/opcodes.lisp':
        '(defwasm "i32.add" #x6a nil () (:binop :i32 :add))\n'
        '(defwasm "i32.atomic.rmw.cmpxchg" #xfe #x48 (:memarg) (:atomic :i32 :atomic :rmw :cmpxchg))\n'
        '(defwasm "i32.bogus" #xff nil () (:binop :i32 :bogus))\n',
    'src/isa/wasm/flow.lisp':
        '(defun wasm-width (ty) (ecase ty ((:i32) 32)))\n'
        '(defun wasm-int (w op mode) (ecase op (:add 1)))\n'
        '(defun wasm-atomic (key) (let ((cmp (member rmw \'(:cmpxchg)))) (ecase rmw (:add 1))))\n'
        '(defun wasm-body (key) (case (first key) ((:binop) 1) (:atomic 2)))\n',
})
vmt = scan.Tree(vm_root)
bm = scan.measure_isa(vmt, 'bpf', rules.ISAS['bpf'])
check('bpf done/grey', (sorted(bm['done']), [f for f in bm['forms'] if f not in bm['done']]),
      (['cbpf:st', 'ebpf:add'], ['ebpf:bad']))
dm = scan.measure_isa(vmt, 'dex', rules.ISAS['dex'])
check('dex done/grey', (sorted(dm['done']), [f for f in dm['forms'] if f not in dm['done']]),
      (['add-int', 'nop'], ['bogus']))
wm = scan.measure_isa(vmt, 'wasm', rules.ISAS['wasm'])
check('wasm done/grey', (sorted(wm['done']), [f for f in wm['forms'] if f not in wm['done']]),
      (['i32.add', 'i32.atomic.rmw.cmpxchg'], ['i32.bogus']))
shutil.rmtree(vm_root)

# ---- machines: components, a skeleton, a shared area, a function table


class Rules:
    COMPONENTS = [dict(key='cpu', label='CPU', cmake=['XSPE_MACHINE_CPU'], guest_kinds=['cpu']),
                  dict(key='video', label='video', guest_kinds=['gpu'], calls=['present']),
                  dict(key='input', label='input', calls=['hid-']),
                  dict(key='storage', label='storage', areas=['dev/blk'], paths=['*/fs.lisp']),
                  dict(key='loader', label='loader', defines=['machine-boot']),
                  dict(key='os', label='OS', cmake=['XSPE_MACHINE_HLE_AREAS'])]
    FUNCTIONS = {'base': [dict(name='calls', source='src/sys/base/gen/t.lisp',
                               table=dict(def_='defdecl', owners=['base'], arg=2),
                               impl=[dict(def_='defimpl', owners=['base'], arg=1)]),
                          dict(name='ipc', source='src/sys/base/gen/i.lisp',
                               table=dict(kind='commands', def_='defiface', owners=['base']),
                               impl=[dict(kind='service', def_='defservice', owners=['base'])])]}


root = tree({
    'src/sys/one/machine.cmake': '# a machine\nset(XSPE_GUESTS toy)\nset(XSPE_MACHINE_BASE sys/base)\n'
                                 'set(XSPE_MACHINE_HLE_AREAS sys/base)\nif(X)\n  message(FATAL_ERROR "no (x")\nendif()\n',
    'src/sys/one/main.lisp': '(defun machine-boot () (hid-pad-buttons 0))\n',
    'src/sys/two/machine.cmake': '# a skeleton\nmessage(FATAL_ERROR "XSPE_MACHINE=two is a skeleton (the CPU\'s "\n'
                                 '    "ISA is not in xspe)")\n',
    'src/sys/two/main.lisp': '(defun machine-boot () 0)\n',
    'src/sys/base/fs.lisp': '(defimpl foo () 0)\n(defservice p "nn::I" (open 0))\n',
    'src/sys/base/gen/t.lisp': '(defdecl 1 foo "Foo") (defdecl 2 bar "Bar") (defdecl 3 foo "again")\n',
    'src/sys/base/gen/i.lisp': '(defiface "nn::I" :commands ((0 open "Open") (1 close "Close")))\n',
})
t = scan.Tree(root)
ms, shared, funcs = machines.measure_machines(t, Rules, {'toy': 'cpu'})
check('machine components', ms['one']['components'],
      {'cpu': True, 'video': False, 'input': True, 'storage': True, 'loader': True, 'os': True})
check('machine skeleton', (ms['one']['skeleton'], ms['two']['skeleton']), (False, True))
check('skeleton all grey', any(ms['two']['components'].values()), False)
check('shared area', shared, {'base': {'shared_by': ['one']}})
check('function table', funcs['base'][0]['cells'], [('foo', True), ('bar', False)])
check('ipc commands', funcs['base'][1]['cells'], [('nn::I Open', True), ('nn::I Close', False)])
check('ipc command groups', funcs['base'][1]['groups'], ['nn::I', 'nn::I'])
shutil.rmtree(root)

# ---- the NID, module and numbered tables (orbis's, the PS3's) and the string implementations
check('orbis nid', machines.orbis_nid('sceKernelUsleep'), '1jfXLRVzisc')


class Rules2:
    COMPONENTS = {}
    FUNCTIONS = {'lib': [
        dict(name='NIDs', table=dict(kind='library', def_='deflib', owners=['lib']),
             impl=[dict(kind='strings', nid=True, args=2, def_='defhle', owners=['lib']),
                   dict(kind='strings', nid=True, args=1, def_='defpair', owners=['lib'])]),
        dict(name='funcs', table=dict(kind='module', def_='defmod', owners=['lib']),
             impl=[dict(kind='strings', args='rest', def_='defok', owners=['lib'])]),
        dict(name='calls', table=dict(kind='numbered', def_='defcalls', owners=['lib'], fixed='calls'),
             impl=[dict(kind='strings', args=2, def_='defcall', owners=['lib'])])]}


root = tree({
    'src/sys/lib/gen/t.lisp': '(deflib "libA" ("1jfXLRVzisc" "sceKernelUsleep") ("AAAAAAAAAAA" nil) ("BBBBBBBBBBB" nil))\n'
                              '(deflib "libB" ("%s" "b") ("CCCCCCCCCCC" nil))\n'
                              '(defmod "m1" "f" "g") (defmod "m2" "h")\n(defcalls (1 "one") (2 "two"))\n'
                              % machines.orbis_nid('b'),
    'src/sys/lib/h.lisp': '(defhle "x" "sceKernelUsleep" ()) (defhle "x" "#AAAAAAAAAAA" ())\n'
                          '(defpair ("b" "zz") ()) (defok "g" "h") (defcall 2 "two" ())\n',
})
t = scan.Tree(root)
_, _, funcs = machines.measure_machines(t, Rules2, {})
check('nid table', funcs['lib'][0]['cells'], [('libA sceKernelUsleep', True), ('libA AAAAAAAAAAA', True),
                                              ('libA BBBBBBBBBBB', False), ('libB b', True), ('libB CCCCCCCCCCC', False)])
check('nid groups', funcs['lib'][0]['groups'], ['libA', 'libA', 'libA', 'libB', 'libB'])
check('module table', (funcs['lib'][1]['cells'], funcs['lib'][1]['groups']),
      ([('m1 f', False), ('m1 g', True), ('m2 h', True)], ['m1', 'm1', 'm2']))
check('numbered table', (funcs['lib'][2]['cells'], funcs['lib'][2]['groups']),
      ([('one', False), ('two', True)], ['calls', 'calls']))
shutil.rmtree(root)

# ---- the treemap: the rectangles tile the space, areas in proportion
sizes = [6, 6, 4, 3, 2, 2, 1]
rects = treemap.squarify(sizes, 0, 0, 6, 4)
check('treemap area', round(sum(w * h for _, _, w, h in rects), 6), 24.0)
check('treemap proportions', [round(w * h, 6) for _, _, w, h in rects], [6.0, 6.0, 4.0, 3.0, 2.0, 2.0, 1.0])
check('treemap inside', all(x >= -1e-9 and y >= -1e-9 and x + w <= 6 + 1e-9 and y + h <= 4 + 1e-9
                            for x, y, w, h in rects), True)
check('treemap first row', [tuple(round(v, 6) for v in r) for r in rects[:2]], [(0, 0, 3, 2), (0, 2, 3, 2)])

# ---- the SVG: headings, both colour schemes, a hover title per tile; the badge
tiles = [{'label': 'toy', 'done': 1, 'total': 3, 'title': 'toy: 1/3', 'todo': ['b', 'c']},
         {'label': 'none', 'done': 0, 'total': 0, 'title': 'none', 'todo': []}]
svg = render.svg([{'title': 'Toys', 'sections': [{'title': 'Small', 'tiles': tiles}]}])
check('svg heading', 'Toys: 33.33% (1/3)' in svg, True)
check('svg dark scheme', '@media (prefers-color-scheme:dark)' in svg, True)
check('svg title', svg.count('<title>'), 1)
check('badge', '50.0%' in render.badge('ISAs', '50.0%', 50.0), True)

# ---- the history: one point a day from the first-parent commits, measured once
root = tree({'src/a.lisp': '(x)\n'})
env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
           GIT_COMMITTER_EMAIL='t@t', TZ='UTC')


def run(*args, date=None):
    e = dict(env, GIT_COMMITTER_DATE=date, GIT_AUTHOR_DATE=date) if date else env
    subprocess.run(['git', '-C', root] + list(args), check=True, capture_output=True, env=e)


run('init', '-q', '-b', 'main')
run('add', '.')
run('commit', '-q', '-m', 'one', date='2026-01-01T10:00:00Z')
with open(os.path.join(root, 'src/b.lisp'), 'w') as f:
    f.write('(y)\n')
run('add', '.')
run('commit', '-q', '-m', 'two', date='2026-01-01T20:00:00Z')
with open(os.path.join(root, 'src/c.lisp'), 'w') as f:
    f.write('(z)\n')
run('add', '.')
run('commit', '-q', '-m', 'three', date='2026-01-03T09:00:00Z')
calls = []


def fake(tree_root):
    n = len([x for x in os.listdir(os.path.join(tree_root, 'src'))])
    calls.append(n)
    return {'totals': {'isas': [n, 3], 'machines': [0, 1], 'components': [0, 1], 'functions': [0, 0]}}


cache = os.path.join(root, 'history.json')
pts = history.update(root, cache, 'main', measure=fake)
check('history days', [(p['date'], p['isas']) for p in pts], [('2026-01-01', [2, 3]), ('2026-01-03', [3, 3])])
pts = history.update(root, cache, 'main', measure=fake)
check('history cached', calls, [2, 3])
check('history chart', history.chart(pts).count('<circle'), 4)
many = [dict(pts[0], date='2026-%02d-%02d' % (1 + i // 28, 1 + i % 28)) for i in range(400)]
check('history page small', len(pages.history(many, True)) < 16 * 1024, True)
shutil.rmtree(root)

import devices as devices_mod
import hosts as hosts_mod
import mame as mame_mod
import progress as progress_mod

# ---- Generic ISA auto-discovery (def* macro, -refused, def*enc, and dispatch)
aroot = tree({
    'src/isa/foo/files.cmake': '',
    'src/isa/foo/sem.lisp': '(deffoo add 1) (deffoo sub 2) (deffoo mul 3) (deffoo-refused bad 4)\n',
    'src/isa/bar/files.cmake': '',
    'src/isa/bar/gen/opcodes.lisp': '(defbarenc a "0") (defbarenc b "1") (defbarenc c "2")\n',
    'src/isa/bar/sem.lisp': '(defbar a 1) (defbar b 2)\n',
    'src/isa/baz/files.cmake': '',
    'src/isa/baz/exec.lisp': '(defun baz-step (c op) (case op (#x00 1) (#x01 2) (#xFF (raise :not-described))))\n',
})
ares = scan.measure_isas(scan.Tree(aroot), {})
check('auto def* + refused', (len(ares['foo']['done']), len(ares['foo']['forms'])), (3, 4))
check('auto def*enc + sem', (len(ares['bar']['done']), len(ares['bar']['forms'])), (2, 3))
check('auto dispatch', (len(ares['baz']['done']), len(ares['baz']['forms'])), (2, 3))
shutil.rmtree(aroot)

# ---- Hosts (4 layers), 1+2-level src/dev categories, 2-level src/sys + src/os
hroot = tree({
    'src/isa/x86/cpuhost.cmake': '# x86\n',
    'src/isa/x86/sem.lisp': '(defx86 nop)\n',
    'src/isa/a64/cpuhost.cmake': '# a64\n',
    'src/isa/a64/sem.lisp': '(defa64 nop)\n',
    'src/isel/x86.lisp': '(define-isel-host :x86)\n',
    'src/isel/x86vec.lisp': '(defun v () 0)\n',
    'src/isel/a64.lisp': '(define-isel-host :a64)\n',
    'src/rec/emitx86.lisp': '(defun e () 0)\n',
    'src/rec/genx86.lisp': '(defun g () 0)\n',
    'src/rec/ppcx86.lisp': '(defun p () 0)\n',
    'src/rec/emita64.lisp': '(defun e () 0)\n',
    'src/rec/ppca64.lisp': '(defun p () 0)\n',
    'tools/ctil/resolute/unix/unix.c': 'int x;\n',
    'tools/ctil/resolute/android/app.c': 'int y;\n',
    'src/files.cmake': 'set_property(CACHE XSPE_GPU PROPERTY STRINGS vk adreno agx)\n'
                       'if(XSPE_GPU STREQUAL "agx")\n  message(FATAL_ERROR "refused")\nendif()\n'
                       'if(XSPE_GPU MATCHES "^(vk|adreno)$")\n  set(XSPE_GPU_HAS_RASTER ON)\nendif()\n',
    'src/dev/ay8910/ay8910.lisp': ';;;; ay8910.lisp - PSG sound chip\n',
    'src/dev/crypto/tsec/tsec.lisp': ';;;; tsec.lisp - security engine\n',
    'src/dev/soc/tegra/apbdma.lisp': ';;;; apbdma.lisp - Tegra APB DMA\n',
    'src/os/android/main.lisp': '(defun os () 0)\n',
    'src/sys/android/arm64/machine.cmake': 'set(XSPE_GUESTS a64)\nset(XSPE_MACHINE_OS android)\n',
    'src/sys/android/arm64/main.lisp': '(defun machine-boot () (present-show))\n',
})
ht = scan.Tree(hroot)
hd = hosts_mod.measure(ht)
check('hosts rec count', hd['totals']['rec'], [2, 2])
check('hosts os count', hd['totals']['os'], [2, 2])
check('hosts present count', hd['totals']['present'], [2, 3])
dd = devices_mod.measure(ht)
check('devices 1+2 level categories', (dd['total'], dd['counts']['audio'], dd['counts']['crypto'], dd['counts']['soc']),
      (3, 1, 1, 1))
ms2, _, _ = machines.measure_machines(ht, Rules, {'a64': 'cpu', 'x86': 'cpu'})
check('2-level sys machine found', 'android/arm64' in ms2 and ms2['android/arm64']['components']['os'], True)
os2 = machines.discover_os_layers(ht, ms2)
check('os layer found', 'android' in os2 and os2['android']['used_by'], ['android/arm64'])
shutil.rmtree(hroot)

# ---- Full 40k+ MAME oracle catalog cross-link + paginated pages (< 16 KB each)
mroot = tree({
    'src/isa/z80/sem.lisp': '(x)\n',
    'src/isa/m68k/sem.lisp': '(x)\n',
    'src/isa/m6809/sem.lisp': '(x)\n',
    'src/isa/voodoo/sem.lisp': '(x)\n',
    'src/dev/ay8910/ay8910.lisp': '(x)\n',
    'src/dev/i8255/i8255.lisp': '(x)\n',
    'src/dev/tms9918/tms9918.lisp': '(x)\n',
    'src/dev/pokey/pokey.lisp': '(x)\n',
    'src/sys/msx1/machine.cmake': 'set(XSPE_MACHINE_CPU z80)\n',
    'src/sys/msx1/main.lisp': '(defun boot () 0)\n',
    'src/sys/atari/atari800/machine.cmake': 'set(XSPE_MACHINE_CPU m6502)\n',
    'src/sys/atari/atari800/main.lisp': '(defun boot () 0)\n',
    'src/sys/snes/machine.cmake': 'set(XSPE_MACHINE_CPU m6502)\n',  # skeleton (no .lisp)
})
mdata = mame_mod.measure(scan.Tree(mroot))
check('mame 40k+ sets loaded', mdata['totals']['sets'][1] > 40000, True)
check('mame 1+2 level active hit', mdata['status_drivers']['active'] >= 2, True)
check('mame ready drivers positive', mdata['status_drivers']['ready'] > 0, True)
mpages = pages.mame_pages({'mame': mdata}, 'abc1234 2026-12-13', True)
check('mame pages all < 16KB', all(len(v.encode('utf-8')) < 16 * 1024 for v in mpages.values()), True)
check('mame index has 43616', str(mdata['totals']['sets'][1]) in mpages['mame.html'], True)
check('mame treemap svg has 43616 sets', '43616' in render.svg(progress_mod.mame_panels({'mame': mdata}), width=1200), True)
check('mame page links mame.svg', 'mame.svg' in mpages['mame.html'] and 'mame.png' in mpages['mame.html'], True)
# ---- per-ISA detail pages for incomplete ISAs
id_pages = pages.isa_detail_pages({
    'isas': {
        'doneisa': {'kind': 'cpu', 'done': 2, 'total': 2, 'note': '', 'todo': [], 'groups': {'': [2, 2]}},
        'partisa': {'kind': 'cpu', 'done': 1, 'total': 3, 'note': 'partial', 'todo': ['op_b', 'op_c'],
                    'groups': {'alu': [1, 2], 'fp': [0, 1]}},
    }
}, 'abc1234 2026-12-13')
check('isa detail only incomplete', list(id_pages.keys()), ['isa/partisa.html'])
check('isa detail lists todo & groups', '<code>op_b</code>' in id_pages['isa/partisa.html']
      and 'alu' in id_pages['isa/partisa.html'] and len(id_pages['isa/partisa.html'].encode('utf-8')) < 16 * 1024, True)
big_pages = pages.isa_detail_pages({
    'isas': {
        'bigapi': {
            'kind': 'api', 'done': 10, 'total': 360, 'note': '',
            'todo': ['IFace%d::Method%d' % (i // 3, i) for i in range(350)],
            'groups': {'ID3D12InterfaceLongName%03d' % i: [0, 3] for i in range(120)},
        }
    }
}, 'abc1234 2026-12-13')
check('isa detail paginates 120+ groups < 16KB',
      len(big_pages) >= 2 and all(len(v.encode('utf-8')) < 16 * 1024 for v in big_pages.values()), True)
check('deferred webkit filter', (progress_mod.is_deferred_hle_group('libSceNKWebKit'),
                                 progress_mod.is_deferred_hle_group('libSceJsc'),
                                 progress_mod.is_deferred_hle_group('libSceWebBrowserDialog')),
      (True, True, False))

moved = tree({
    'src/other/core/ops.lisp': '(in-package :isa.demo)\n(definsn demo add "0" 1) (definsn demo sub "1" 0)\n',
    'src/other/core/meta.lisp': '(in-package :isa.demo)\n(defmodel test :isa demo :role :gpu)\n',
    'src/other/backend.lisp': '(in-package :isel)\n(define-isel-host :demo-scalar)\n(defhost sample () u32 1)',
    'src/os/common/table.lisp': '(in-package :os.orbis)\n(deforbis-library "Test" ("AAAAAAAAAAA" nil) ("BBBBBBBBBBB" nil))',
    'src/sys/ps5/machine.cmake': 'set(XSPE_MACHINE_OS orbis)',
    'src/sys/ps5/new.lisp': '(in-package :os.orbis)\n(defhle-todo "Test" "#AAAAAAAAAAA" :ret :i32 :args () "#BBBBBBBBBBB" :ret :i32 :args ())',
    'src/other/service.lisp': '(in-package :os.horizon.service)\n(defipc-command "I" 1 "Call" (work))',
})
mt = scan.Tree(moved)
demo = scan.measure_isas(mt, rules.ISAS)['demo']
check('moved instructions', (demo['kind'], demo['forms']), ('gpu', ['add', 'sub']))
mh = hosts_mod.measure(mt)
check('moved selector', mh['isel']['gpu'][0]['tags'], ['demo-scalar'])
check('host ABI', mh['bindings'], {'isel': 1})
mf = machines.measure_machines(mt, rules, {})[2]
check('grouped machine stubs', mf['orbis'][0]['states'], ['stub', 'stub'])
check('moved commands', mf['horizon'][0]['states'], ['impl'])
shutil.rmtree(moved)

# ---- 3-state OS HLE (Horizon defipc-command, defhook, 3DS defctr-command: impl vs stub vs unimpl)
h_ipc_root = tree({
    'src/sys/horizon/ipc/iface.lisp': '; ipc\n',
    'src/sys/horizon/service/acc.lisp':
        '(defipc-command "nn::acc::I" 0 "Real" :outs ((x i32)) (setq x 1) rc-ok)\n'
        '(defipc-command "nn::acc::I" 1 "StubBody" rc-ok)\n'
        '(defipc-command "nn::acc::I" 2 "StubKw" :stub t)\n'
        '(defipc-command "nn::acc::I" 3 "Unimpl")\n',
    'src/sys/horizon/nn/hook.lisp': '; hook\n',
    'src/sys/horizon/nn/alloc.lisp':
        '(defhook h-real "malloc" :family alloc :args ((s :u64)) (alloc-take s))\n'
        '(defhook h-stub "nop_fn" :family alloc :args () 0)\n',
})
_, _, h_funcs = machines.measure_machines(scan.Tree(h_ipc_root), rules, {})
h_by = {t['name']: t for t in h_funcs['horizon']}
check('horizon defipc-command 3-state', h_by['IPC commands']['states'], ['impl', 'stub', 'stub', 'unimpl'])
check('horizon defhook 3-state', h_by['SDK hooks']['states'], ['impl', 'stub'])
shutil.rmtree(h_ipc_root)

# ---- Zero-file auto pairs, host-neutral space/aot, insn-host, GRV filtering, dx8 vs agx, wasm os_vm
auto_root = tree({
    'src/isa/x86/cpuhost.cmake': '# x86\n',
    'src/isa/x86/sem.lisp': '(defx86 nop)\n',
    'src/isa/rv64/cpuhost.cmake': '# rv64\n',
    'src/isa/rv64/sem.lisp': '(defrv nop)\n',
    'src/isa/cbc/sem.lisp': '(defcbc nop)\n',
    'src/isa/wasm/sem.lisp': '(defwasm nop)\n',
    'src/isel/x86.lisp': '(define-isel-host :x86)\n',
    'src/isel/rv64.lisp': '(insn-host \'isa.rv64::rv64 :form-bytes 4)\n',
    'src/isel/grvspv.lisp': '(defun g () 0)\n',
    'src/isel/grvop.lisp': '(defun g () 0)\n',
    'src/isel/grvxl.lisp': '(define-isel-host :grv-gpu-int)\n',
    'src/rec/guest.lisp': '(defun g () 0)\n',
    'src/rec/space.lisp': '(defun s () 0)\n',
    'src/rec/aot.lisp': '(defun a () 0)\n',
    'src/rec/emitx86.lisp': '(defun rec-aot-emit-thunk () 0)\n',
    'src/rec/genx86.lisp': '(defun g () 0)\n',
    'src/rec/emitrv64.lisp': '(defmacro define-rec-wide-space (s) s) (defun rec-aot-emit-thunk () 0)\n',
    'src/rec/genrv64.lisp': '(defun g () 0)\n',
    'cmake/pairplans.cmake': 'set(XSPE_AUTO_PAIR_ppcx86 ":guest isa.ppc::ppu :host :x86")\n'
                             'set(XSPE_AUTO_PAIR_spux86 ":guest isa.spu::spu :host :x86")\n'
                             'set(XSPE_AUTO_PAIR_a64x86 ":guest isa.a64::a64 :host :x86")\n'
                             'set(XSPE_AUTO_PAIR_cbcx86 ":guest isa.cbc::cbc :host :x86")\n',
    'cmake/recpairs.cmake': 'set(XSPE_REC_PAIR_MODELS_mipsx86 vr4300)\n',
    'tools/cbcaot/CMakeLists.txt': 'xspe_rec_auto_guest(cbcaot_rv64_lisp "${gen}" cbc rv64)\n',
    'src/files.cmake':
        'set_property(CACHE XSPE_GPU PROPERTY STRINGS auto vk dx8 agx)\n'
        'if(XSPE_GPU STREQUAL "vk")\n  set(XSPE_GPU_ISAS vk)\n'
        'elseif(XSPE_GPU STREQUAL "dx8")\n  if(NOT XSPE_PLATFORM STREQUAL "win32")\n'
        '    message(FATAL_ERROR "dx8 needs win32")\n  endif()\n'
        'elseif(XSPE_GPU STREQUAL "agx")\n  message(FATAL_ERROR "XSPE_GPU=agx: refused")\nendif()\n'
        'if(XSPE_GPU MATCHES "^(vk)$")\n  set(XSPE_GPU_HAS_RASTER ON)\nendif()\n',
    'src/sys/cbc/machine.cmake': 'set(XSPE_GUESTS cbc)\nset(XSPE_MACHINE_REC cbc)\n',
    'src/sys/cbc/main.lisp': '(defun machine-boot () 0)\n',
    'src/sys/wasm/machine.cmake': 'set(XSPE_GUESTS wasm)\n',
    'src/sys/wasm/main.lisp': '(defun machine-boot () 0)\n',
})
at = scan.Tree(auto_root)
ah = hosts_mod.measure(at)
rec_by = {r['id']: r for r in ah['rec']}
check('auto rec hosts active', ah['totals']['rec'], [2, 2])
check('auto x86 full tier', (rec_by['x86']['tier'], rec_by['x86']['space'], rec_by['x86']['aot']), ('full', True, True))
check('auto rv64 active tier', (rec_by['rv64']['tier'], rec_by['rv64']['space'], rec_by['rv64']['aot'], rec_by['rv64']['guests']),
      ('active', True, True, ['cbc']))
cpu_by = {c['id']: c for c in ah['isel']['cpu']}
check('insn-host rv64 SAT', cpu_by['rv64']['sat_host'], True)
check('grv excluded from cpu isel', 'grv' in cpu_by, False)
check('grv helpers excluded', [g['id'] for g in ah['isel']['grv']], ['spv'])
pres_by = {p['id']: p for p in ah['present']}
check('auto skipped from presenters', 'auto' in pres_by, False)
check('dx8 platform guard not refused', (pres_by['dx8']['tier'], pres_by['dx8']['refused']), ('presenter', False))
check('agx unconditionally refused', (pres_by['agx']['tier'], pres_by['agx']['refused']), ('bringup', True))
ams, _, _ = machines.measure_machines(at, rules, {'cbc': 'vm', 'wasm': 'vm'})
check('cbc auto rec_hosts multi', (ams['cbc']['rec_hosts'], ams['cbc']['tier']), (['rv64', 'x86'], 'native_multi'))
check('wasm categorized as os_vm', ams['wasm']['category'], 'os_vm')
shutil.rmtree(auto_root)

# ---- Group 17/18 sync: unified arm/nvsass, declarative gx, deflayers ISAs, recpairs auto derivation,
#      XSPE_CPU_HOST_NAMES, define-machine-entry, files.cmake os/ refs, step kernels, libc, xcc front ends
g18_root = tree({
    'src/isa/arm/cpuhost.cmake': 'set(XSPE_CPU_HOST_NAMES a64)\nset(XSPE_CPU_HOST_REC_FAMILY_a64 a64)\n',
    'src/isa/arm/a32/gen/enc.lisp': '(defa32enc add-r "0" :set :a32)\n',
    'src/isa/arm/a32/int.lisp': '(defa32 add-r (set-reg 0 1))\n',
    'src/isa/arm/a64/gen/enc.lisp': '(defa64enc add-64 "0" :sail "aarch64_integer")\n',
    'src/isa/arm/a64/int.lisp': '(defa64w add (w) (set-reg 0 1))\n',
    'src/isa/arm/a64/package.lisp': '(defpackage :isa.a64)\n',
    'src/isa/nvsass/model/sm53.lisp': '(in-package :isa.nvsass)\n(defmodel sm53 :isa nvsass :role :gpu)\n',
    'src/isa/nvsass/model/sm86.lisp': '(in-package :isa.nvsass)\n(defmodel sm86 :isa nvsass :role :gpu)\n',
    'src/isa/nvsass/model/sm89.lisp': '(in-package :isa.nvsass)\n(defmodel sm89 :isa nvsass :role :gpu)\n',
    'src/isa/nvsass/gen/sm53-enc.lisp': '(defsm53enc iadd-r "0")\n',
    'src/isa/nvsass/sm53-int.lisp': '(defsm53 iadd-r (set-reg 0 1))\n',
    'src/isa/nvsass/gen/sm86-enc.lisp': '(defsm86enc sel-rr "0")\n(defsm86enc qmma "1")\n',
    'src/isa/nvsass/gen/sm89-enc.lisp':
        '(defsm89enc sel-rr "0")\n(defsm89enc qmma "1")\n'
        '(defsm89enc fadd-rr "2")\n(defsm89enc dadd-rr "3")\n'
        '(defsm89enc hadd2-rr "4")\n(defsm89enc hfma2-rr "5")\n'
        '(defsm89enc mufu-rr "6")\n(defsm89enc mufu-ir "7")\n'
        '(defsm89enc i2f-cr "8")\n(defsm89enc i2f-ur "9")\n',
    'src/isa/nvsass/sass128-int.lisp':
        '(defmacro define-sass128-int (isa) `(progn (,defalu-mac sel (op)) ,@(when is-sm89 `((,def-mac qmma (op))))))\n',
    'src/isa/nvsass/sass128-fpu.lisp':
        '(defmacro defsm89-fadd-form (name doc b) `(defsm89 ,name ,b))\n'
        '(defmacro defsm89-unary-b (stem doc fn a) nil)\n'
        '(defmacro defsm89-i2f-forms (stem doc) nil)\n'
        '(defmacro define-sass128-fpu (isa) `(progn ,@(if is-sm89 `((defsm89-fadd-form fadd-rr "FADD" 0) '
        '(defsm89-unary-b mufu "MUFU" f ()) (defsm89-i2f-forms i2f "I2F")) nil)))\n',
    'src/isa/nvsass/sass128-fp64.lisp':
        '(defmacro defsm89-f64-form (name doc fn a k) nil)\n'
        '(defmacro define-sass128-fp64 (isa) `(progn ,@(if is-sm89 `((defsm89-f64-form dadd-rr "DADD" f () :reg)) nil)))\n',
    'src/isa/nvsass/sass128-fp16.lisp':
        '(defmacro defsm89-hvec-form (name doc fn s) nil)\n'
        '(defmacro defsm89-hfma2-form (name doc b c) nil)\n'
        '(defmacro define-sass128-fp16 (isa) `(progn ,@(if is-sm89 `((defsm89-hvec-form hadd2-rr "HADD2" f :reg) '
        '(defsm89-hfma2-form hfma2-rr "HFMA2" :reg :reg)) nil)))\n',
    'src/isa/gx/cmd.lisp': '(defgxcmd nop "00000000" "" nil)\n',
    'src/isa/gx/regs.lisp': '(defbpreg bpmask #xFE () "mask" nil)\n',
    'src/isa/demo_vid/pixel.lisp': '(in-package :isa.demo_vid)\n(deflayers picture (:layer bg) (:sprites obj))\n',
    'src/isel/a64.lisp': '(define-isel-host :a64)\n',
    'src/rec/emita64.lisp': '(defun e () 0)\n',
    'src/rec/gena64.lisp': '(defun g () 0)\n',
    'src/rec/a64.lisp': '(defun r () 0)\n',
    'cmake/recpairs.cmake': 'set(XSPE_REC_NO_HOST_z80 a64)\nfunction(xspe_rec_auto_guests out root)\nendfunction()\n',
    'src/core/step.lisp': '(in-package :core)\n(define-step S1 (32 a b) (+ a b))\n(define-step s1 (32 a b) (+ a b))\n',
    'src/core/crypto/sha256.lisp': '(in-package :core)\n(define-kernel SHA256-BLOCKS (h ea n) (s1 h ea))\n(define-kernel sha256-blocks (h ea n) (s1 h ea))\n',
    'src/core/crypto/crc-modes.lisp': '(in-package :core)\n(define-crc32 crc32-bytes s1 tbl 1)\n',
    'src/lib/libc/string.lisp': '(in-package :libc)\n(deflibc "memcpy" () nil)\n',
    'src/lib/libc/stdio.lisp': '(in-package :libc)\n(defcfun "fopen" () nil)\n',
    'src/lib/libc/stdbit.lisp': '(in-package :libc)\n(defmacro stdbit (s) nil)\n',
    'tools/xcc/src/ir.lisp': '(in-package :xcc)\n',
    'tools/xcc/src/cgram.lisp': '(in-package :xcc)\n',
    'tools/xcc/src/rsfront.lisp': '(in-package :xcc)\n',
    'tools/xcc/rust/gram.lisp': '(in-package :xcc.rust)\n',
    'tools/xcc/src/cxfront.lisp': '(in-package :xcc)\n',
    'tools/xcc/cxx/gram.lisp': '(in-package :xcc.cxx)\n',
    'src/os/myos/hle.lisp': '(in-package :os.myos)\n',
    'src/sys/board/machine.cmake': 'set(XSPE_GUESTS arm demo_vid)\nset(XSPE_MACHINE_REC a64)\n',
    'src/sys/board/files.cmake': 'include(${CMAKE_CURRENT_LIST_DIR}/../../os/myos/files.cmake)\n',
    'src/sys/board/main.lisp': '(define-machine-entry)\n(define-layer-rows pic isa.demo_vid:picture (vram i i))\n',
})
g18_data = progress_mod.measure(g18_root)
check('g18 unified arm a32+a64', (g18_data['isas']['arm']['done'], g18_data['isas']['arm']['total']), (2, 2))
check('g18 unified nvsass sm53+sm86+sm89 wrappers', (g18_data['isas']['nvsass']['done'], g18_data['isas']['nvsass']['total']), (12, 13))
check('g18 declarative gx', (g18_data['isas']['gx']['done'], g18_data['isas']['gx']['total']), (2, 2))
check('g18 deflayers isa', (g18_data['isas']['demo_vid']['kind'], g18_data['isas']['demo_vid']['done'], g18_data['isas']['demo_vid']['total']), ('gpu', 2, 2))
check('g18 cpuhost XSPE_CPU_HOST_NAMES', [h['id'] for h in g18_data['hosts']['isel']['cpu'] if h['cpuhost']], ['a64'])
check('g18 recpairs auto derivation', g18_data['machines']['board']['rec_hosts'], ['a64'])
check('g18 board loader+video+os', (g18_data['machines']['board']['components']['loader'],
                                    g18_data['machines']['board']['components']['video'],
                                    g18_data['machines']['board']['components']['os']), (True, True, True))
check('g18 files.cmake os layer', g18_data['os_layers']['myos']['used_by'], ['board'])
check('g18 declarative counts', (g18_data['declarative']['deflayers'], g18_data['declarative']['layer_rows'],
                                 g18_data['declarative']['steps'], g18_data['declarative']['kernels'],
                                 g18_data['declarative']['libc_deflibc'], g18_data['declarative']['libc_defcfun'],
                                 g18_data['declarative']['xcc_frontends']),
      (1, 1, 1, ['crc32-bytes', 'sha256-blocks'], 1, 1, ['C', 'Rust', 'C++23']))
shutil.rmtree(g18_root)

# ---- honest blocks: newer definition forms counted, extension commands and unsourced names apart
import custom   # noqa: E402
ht_files = {
    'src/isa/vk/files.cmake': '',
    'src/isa/vk/gen/providers.lisp':
        '(vk-provider "VK_BASE_VERSION_1_0" (:kind :feature))\n(vk-provider "VK_KHR_x" (:kind :extension))\n',
    'src/isa/vk/gen/cmds.lisp':
        '(vk-command "vkA" "void" (:in "VK_BASE_VERSION_1_0"))\n(vk-command "vkB" "void" (:in "VK_BASE_VERSION_1_0"))\n'
        '(vk-command "vkC" "void" (:in "VK_BASE_VERSION_1_0"))\n(vk-command "vkD" "void" (:in "VK_BASE_VERSION_1_0"))\n'
        '(vk-command "vkEKHR" "void" (:in "VK_KHR_x"))\n(vk-command "vkFKHR" "void" (:in "VK_KHR_x"))\n'
        '(vk-command "vkGNV" "void" (:in "registry"))\n',
    'src/isa/vk/sem.lisp':
        '(defvk vkA () nil)\n(definsn vk vkB () nil)\n(define-vk-transfers (vkC (a b) x nil y nil))\n'
        '(definsn vk vkEKHR () nil)\n(definsn other vkD () nil)\n',
    'src/isa/adreno/files.cmake': '',
    'src/isa/adreno/gen/ir3.lisp':
        '(defir3-leaf "add" "#instruction" 1)\n(defir3-leaf "call" "#instruction" 2)\n'
        '(defir3-leaf "bary" "#instruction" 3)\n(defir3-leaf "shb" "#instruction" 4)\n'
        '(defir3-leaf "todo" "#instruction" 5)\n',
    'src/isa/adreno/alu.lisp': '(defir3sem "add" (32) :none "f" 0)\n(defir3none "why" "shb" "bary")\n',
    'src/isa/adreno/ir3sem.lisp': '(defir3sem "bary" (32) :interp "f" 0)\n(defir3opnone "why" "call")\n',
    'src/isa/lm32/files.cmake': '',
    'src/isa/lm32/enc.lisp': '(deflm32enc lb 1)\n(deflm32enc sb 2)\n',
    'src/isa/lm32/ops.lisp': '(define-lm32-load lb () 8)\n(define-lm32-store sb () 8)\n',
    'src/isa/microblaze/files.cmake': '',
    'src/isa/microblaze/enc.lisp': '(defmbenc lbu 1)\n',
    'src/isa/microblaze/mem.lisp': '(mb-def-vload lbu (:asm "lbu") "d" 8 f g)\n',
    'src/isa/tricore/files.cmake': '',
    'src/isa/tricore/enc.lisp': '(deftricoreenc bo.cachea-i 1)\n(deftricoreenc other 2)\n',
    'src/isa/tricore/sys.lisp': '(def-tc-cache-nops (bo.cachea-i :none))\n',
}
ht_root = tree(ht_files)
htt = scan.Tree(ht_root)
def part(n):
    m = scan.measure_isa(htt, n, rules.ISAS[n])
    return (sorted(m['done']), m['forms'], [(a['key'], a['done'], a['total'], a['todo']) for a in m['apart']])
check('vk core and extensions', part('vk'), (['vka', 'vkb', 'vkc'], ['vka', 'vkb', 'vkc', 'vkd'],
                                             [('ext', 1, 3, ['vkfkhr', 'vkgnv'])]))
check('adreno unsourced apart', part('adreno'), (['add', 'bary'], ['add', 'bary', 'todo'],
                                                 [('nosource', 0, 2, ['call', 'shb'])]))
check('lm32 load and store macros', part('lm32')[0], ['lb', 'sb'])
check('microblaze vload macro', part('microblaze')[0], ['lbu'])
check('tricore cache nops', part('tricore')[0], ['bo.cachea-i'])
with open(os.path.join(ht_root, 'src/isa/vk/gen/cmds.lisp'), 'a') as f:
    f.write('(vk-command "vkH" "void" (:in "VK_nowhere"))\n')
try:
    custom.vk_extensions(scan.Tree(ht_root), 'src/isa/vk')
    check('vk unknown provider refused', 'no error', 'ValueError')
except ValueError as e:
    check('vk unknown provider refused', 'VK_nowhere' in str(e), True)
os.remove(os.path.join(ht_root, 'src/isa/vk/gen/providers.lisp'))
check('vk older tree without providers splits nothing', custom.vk_extensions(scan.Tree(ht_root), 'src/isa/vk'), set())
shutil.rmtree(ht_root)

fn_root = tree({
    'src/sys/ps3/gen/sys.lisp': '(defps3-syscalls (1 "sys_a") (2 "sys_b") (3 "sys_c"))\n',
    'src/sys/ps3/lv2/a.lisp': '(deflv2 "sys_a" (ok))\n(deflv2 2 "sys_b" () (ok))\n',
    'src/sys/vita/gen/nids.lisp': ''.join('(defvnid %d "%s" "L")\n' % (i, n) for i, n in enumerate('abcdef')),
    'src/sys/vita/hle/a.lisp': '(define-gxm-setters ("a" set-a))\n(define-texture-setters ("b" (x) x))\n'
                               '(defvhle-const 0 "c")\n(defvhle-answer 0 "d")\n(defvhle-todo "e")\n',
})
ft = scan.Tree(fn_root)
def states(system, name):
    spec = [t for t in rules.FUNCTIONS[system] if t['name'] == name]
    return machines.measure_functions(ft, spec)[0]['states']
check('ps3 lv2 named and numbered', states('ps3', 'LV2 syscalls'), ['impl', 'impl', 'unimpl'])
check('vita setters, constants, todo', states('vita', 'NIDs'), ['impl', 'impl', 'stub', 'stub', 'stub', 'unimpl'])
shutil.rmtree(fn_root)

hh_root = tree({
    'src/files.cmake': '',
    'src/isel/f8.lisp': '(define-fixed-host f8 :registers ())\n',
    'src/isel/cil.lisp': '(define-stack-host cil)\n',
    'src/isel/uxn.lisp': '(defun uxn () 0)\n',
    'src/isa/uxn/package.lisp': '(defpackage :isa.uxn)\n',
})
hh = hosts_mod.measure(scan.Tree(hh_root))
check('fixed and stack hosts derived', [(h['id'], h['sat_host']) for h in hh['isel']['cpu'] if h['id'] in ('f8', 'cil')],
      [('cil', True), ('f8', True)])
shutil.rmtree(hh_root)

tl = [{'done': 1, 'total': 1}, {'done': 0, 'ready': 1, 'counts': 1, 'total': 1}]
check('heading counts a working host', render.counted(tl), 2)
pd = {'isas': {'vk': {'kind': 'api', 'done': 1, 'total': 2, 'note': '', 'todo': [], 'counted': 'core',
                      'apart': [{'key': 'ext', 'label': 'extension commands', 'done': 1, 'total': 3, 'todo': []}]}}}
ap = progress_mod.isas_panels(pd)
check('apart panel and note', ([p['title'] for p in ap], ap[0]['sections'][0]['note'],
                               ap[1]['sections'][0]['tiles'][0]['off'], ap[1]['legend'][1]),
      (['Guest ISAs', 'Counted apart from the ISAs'], 'vk: core only, 3 extension commands apart', 'ext',
       ('ext', 'extension commands: 3, 1 with semantics')))
check('apart colour in the style', '.ext{' in render.STYLE and '.nosource{' in render.STYLE, True)

shutil.rmtree(mroot)

print('OK' if not bad else '%d failed' % bad)
sys.exit(1 if bad else 0)
