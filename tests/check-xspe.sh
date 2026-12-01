#!/bin/sh
# tools/gen-xspe.py makes a few models written for it (an encoding string, PowerPC's opcode pieces, a MIPS table
# with two CPU models, an x86 form, a long data form, a model it can't read) into pages tools/check-site.py passes
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-xspe: $*"; exit 1; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
isa="$tmp/xspe/src/isa"
mkdir -p "$isa/demo/gen" "$isa/broken" "$isa/x86"
cat > "$isa/demo/README.md" <<'EOF'
# src/isa/demo: a demo ISA

A model written for tools/gen-xspe.py's test.

## Files

`demo.lisp` and `gen/opcodes.lisp`.
EOF
printf 'list(APPEND XSPE_LISP\n    ${CMAKE_CURRENT_LIST_DIR}/gen/opcodes.lisp\n    ${CMAKE_CURRENT_LIST_DIR}/demo.lisp)\n' \
    > "$isa/demo/files.cmake"
cat > "$isa/demo/gen/opcodes.lisp" <<'EOF'
;;;; opcodes.lisp - generated
(defmipsenc addu "000000 rs:5 rt:5 rd:5 00000100001" :in (:r3000a :r5900))
(defmipsenc mult "000000 rs:5 rt:5 0000000000011000" :in (:r3000a))
(defmipsenc mult "000000 rs:5 rt:5 rd:5 00000011000" :in (:r5900))
EOF
python3 - "$isa/demo/demo.lisp" <<'EOF'
import sys
lines = [';;;; demo.lisp - the demo ISA: one of each kind of definition', '',
         ';; ADD: "rd <- rs + rt" (a comment above the form)',
         '(definsn demo add "0000 rd:4 rs:4 rt:4 .... 1010 00001111" (:asm "add" rd rs rt) (:doc "Add"))',
         '(definsn demo nop "0000000000000000 0000000000000000" (:doc "No operation"))',
         '(defppu addi ((14 6) "rt:5 ra:5 si:16") (:asm "addi" rt ra si) (:doc "Add Immediate")',
         '  (setf (gpr rt) (wrap 64 (+ (gpr ra) (sext 16 si)))))',
         '(defmips addu (:asm "addu" rd rs rt) (:doc "Add Unsigned Word") (set-gpr32 rd (+ (gpr rs) (gpr rt))))',
         '(defmips mult (:only :r5900) (:asm "mult" rd rs rt) (:doc "Multiply Word") nil)',
         "(defmacro helper (x) `(wrap 8 ,x)) ; #\\( a character and a string \"a ) b\"",
         '(defparameter *long*', "  '("] + [f'    (row{k} "a reason")' for k in range(100)] + ['    ))']
open(sys.argv[1], 'w').write('\n'.join(lines) + '\n')
EOF
printf '(defx86 adc.al.imm8 "14 ib"\n  ((dest :fixed gpr 8 :r :fixed 0) (src :imm imm 8 :r))\n  (:asm "ADC AL, imm8") (:page "ADC"))\n' \
    > "$isa/x86/gp.lisp"
printf '(definsn broken a "0101"\n' > "$isa/broken/bad.lisp"

python3 tools/gen-xspe.py "$tmp/xspe" "$tmp/site/manual/xspe" > "$tmp/log" 2>&1
[ $? = 3 ] || { cat "$tmp/log"; fail "not status 3 with a model it can't read"; }
out="$tmp/site/manual/xspe"
grep -q 'gen-xspe: src/isa/broken' "$tmp/log" || fail "the broken model's failure isn't told"
grep -q 'Not made this time' "$out/broken/index.html" || fail "no page in the broken model's place"
grep -q 'href="demo/">demo</a>' "$out/index.html" || fail "the index doesn't list demo"
grep -q '<h2 id="files">Files</h2>' "$out/demo/index.html" || fail "the README isn't on demo's page"
page="$out/demo/demo.html"
[ -f "$page" ] || fail "no demo.html"
grep -q 'id="add"' "$page" || fail "no add"
grep -q 'ADD: &quot;rd &lt;- rs + rt&quot; (a comment above the form)' "$page" || fail "add's comment isn't shown"
python3 - "$page" <<'EOF' || fail "a diagram is wrong"
import re, sys
s = open(sys.argv[1]).read()
def row(name, k=0):
    seg = s[s.index(f'id="{name}"'):]
    rows = re.findall(r'<tr class="firstrow">(.*?)</tr>', seg)
    return ' '.join((v or '.') + (f'/{c}' if c else '') for c, v in re.findall(r'<td(?: colspan="(\d+)")?[^>]*>(.*?)</td>', rows[k]))
assert row('add') == '0 0 0 0 rd/4 rs/4 rt/4 . . . . 1 0 1 0 0 0 0 0 1 1 1 1', row('add')
assert row('addi') == '0 0 1 1 1 0 rt/5 ra/5 si/16', row('addi')
seg = s[s.index('id="mult"'):]
assert 'r5900:' in seg and 'r3000a' not in seg.split('<pre>')[0], 'mult: only the r5900 encoding'
seg = s[s.index('id="addu"'):s.index('id="mult"')]
assert 'r3000a, r5900:' in seg, 'addu: both models'
EOF
grep -q '... more lines\|40 more lines: <a href' "$page" || fail "the long form isn't cut"
grep -q '<code>(defmacro helper)</code>' "$page" || fail "the helper isn't listed"
grep -q '<th>Opcode</th><td class="bits">14 ib</td>' "$out/x86/gp.html" || fail "x86's opcode isn't shown"
cp tools/manual/manual.css "$tmp/site/manual/" 2>/dev/null
python3 tools/check-site.py "$tmp/site" > "$tmp/check" || { cat "$tmp/check"; fail "check-site.py fails the pages"; }
echo "check-xspe: ok"
