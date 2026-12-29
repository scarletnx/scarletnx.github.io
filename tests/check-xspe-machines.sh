#!/bin/sh
# tools/gen-xspe-machines.py reads a machine and a shared chip written for it (an address map with rows in every shape,
# one behind a wrapper; a device whose registers have fields of each kind, a row of them, one written by a macro; a
# card's commands; a sound chip with its voices and the machine's sound; a picture; a unit; an address space) into pages
# tools/check-site.py passes; the links from a map to a device and back, the ranges by address and the bits kept; a word
# it doesn't know, a wrapper that can't be expanded and a form of src/core it doesn't show are named on the page and in
# the output; sources without these forms make an index that says so, status 0; no src/sys is status 1
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-xspe-machines: $*"; exit 1; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
src="$tmp/xspe/src"
mkdir -p "$src/core" "$src/sys/toy" "$src/sys/plain" "$src/dev/audio/beep" "$src/isa/toycpu" "$src/isa/alpha_pic" "$src/isa/beta_pic" "$tmp/none/src/sys/plain" "$tmp/empty/src/isa"
cat > "$src/isa/alpha_pic/pixel.lisp" <<'EOF'
(defpackage :isa.alpha_pic (:use :cl :core))
(in-package :isa.alpha_pic)
(deflayers picture (:size 160 120) (:layer bg (:colour 0)))
EOF
cat > "$src/isa/beta_pic/pixel.lisp" <<'EOF'
(defpackage :isa.beta_pic (:use :cl :core))
(in-package :isa.beta_pic)
(deflayers picture (:size 256 192) (:layer bg (:colour 1)))
EOF
cat > "$src/core/forms.lisp" <<'EOF'
(in-package :core)
(defmacro defbusmap (prefix options &rest lines) (bus-map-form prefix options lines))
(defmacro defnewform (name &rest rows) (new-form name rows))
EOF
cat > "$src/isa/toycpu/files.cmake" <<'EOF'
list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/state.lisp)
EOF
cat > "$src/isa/toycpu/state.lisp" <<'EOF'
(defpackage :isa.toycpu (:use :cl :core))
(in-package :isa.toycpu)
(defbus toy-bus toycpu :order :le :addr-width 16 :sizes (8))
(defconstant +io-port+ #x9000)
EOF
cat > "$src/dev/audio/beep/files.cmake" <<'EOF'
list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/beep.lisp)
EOF
cat > "$src/dev/audio/beep/beep.lisp" <<'EOF'
(defpackage :dev.audio.beep (:use :cl :core))
(in-package :dev.audio.beep)
(defdevice beep-reg :size 4 :width 8 :with ((beep beep)))
(defdevreg beep-reg period (0 :count 2 :stride 1) :place (aref (beep-period beep) i))
(define-device-access beep-reg :write beep-poke)
(defvoice beep-tone (n 2)
  (:every (aref (beep-period beep) n) :down (aref (beep-count beep) n))
  (:toggle (aref (beep-out beep) n))   ; the flip-flop
  (:square (aref (beep-out beep) n) 100))
(defvoice beep-noise () (:shift lfsr :right 17 (logxor (ldb (byte 1 0) lfsr) (ldb (byte 1 3) lfsr))) (:on-off lfsr 7) (:sings 3))
(defvoices beep-both ((beep-tone 1) beep-noise) :args ((x u8)))
(defsoundchip beep :divider 16 :step beep-step :out (sum) :voices (beep-tone beep-noise))
EOF
cat > "$src/sys/plain/machine.cmake" <<'EOF'
set(XSPE_MACHINE_NAME "Plain One")
EOF
echo '(defpackage :sys.plain (:use :cl :core)) (defun plain-read (a) a)' > "$src/sys/plain/mem.lisp"
cp "$src/sys/plain/"* "$tmp/none/src/sys/plain/"
cat > "$src/sys/toy/machine.cmake" <<'EOF'
set(XSPE_MACHINE_NAME "Toy One")
set(XSPE_GUESTS toycpu)
list(APPEND XSPE_MACHINE_FILES dev/audio/beep)
EOF
printf '# src/sys/toy: the toy\n\nA board with one <chip>.\n' > "$src/sys/toy/README.md"
cat > "$src/sys/toy/mem.lisp" <<'EOF'
(defpackage :sys.toy (:use :cl :core))
(in-package :sys.toy)
(defun toy-io-read (off) (toy-dev-read off))
(defun toy-io-write (off v) (toy-dev-write off v))
;; what the processor sees
(defbusmap toy-bus (:bits 16 :sizes (8 16) :order :le :open #xFF)
  ;; the boot ROM hides the RAM until the latch is set
  (boot #x0000 #x100 :rom +boot+ :when (= *latch* 0))
  (ram  #x0000 #x8000 :ram +ram+ :mirror #x2000)   ; 8 KiB
  (io   #x8000 #x40 :read (toy-io-read off) :write (toy-io-write off v))
  (port #.+io-port+ 1 :value *port* :access :ro)
  (beep #xA000 4 :write (beep-poke beep off v))
  (odd  #xB000 #x100 :read (odd-read off) :glows 3))
(defbusmap toy-ports (:bits 8)
  (vdp (:decode #xC1 #x80) :read (vdp-read) :write :ignored))
;; the form as src/core/bus.lisp had it
(defbusmap toy-old toycpu :order :be :addr-mask #xFFFF
  :devices ((uart #x100 #x10 :read uart-read :write uart-write :share 20000)
            ;; no wait states
            (fast #x200 #x100 :ram t)))
(defbusmap isa.toycpu::toy-bus toycpu :order :le :sizes (8) :devices ((all 0 #x8000 :ram t)))
(defmacro def-two-maps (a b) `(progn (defbusmap ,a (:bits 8) (x 0 1 :value *x*)) (defbusmap ,b (:bits 8) (y 1 1 :value *y*))))
(def-two-maps left right)
(defmacro def-broken-map (a) `(defbusmap ,a (:bits ,(no-such-function a)) (x 0 1 :value *x*)))
(def-broken-map broken)
(defnewform toy-new (a 1))
EOF
cat > "$src/sys/toy/dev.lisp" <<'EOF'
(in-package :sys.toy)
;; the board's only device
(defdevice toy-dev :size #x40 :width 32)
(defdevreg toy-dev ctrl #x00 :reset #x10
  :fields ((enable 0 1) (mode 4 2) (busy 7 1 :ro) (irq 8 1 :w1c) (halt 9 1 :clear-set 10) (go 16 1 :act ((toy-start v)))))
(defdevreg toy-dev status #x04 :access :ro :read (toy-status))
(defdevreg toy-dev mask   #x08 :keep #xF0F)
(defdevreg toy-dev chan  (#x20 :count 4 :stride 8) :write ((toy-chan i v)))
(defdevreg toy-dev odd    #x0C :sparkles 2)
(defmacro def-pair (name at) `(progn (defdevreg toy-dev ,name ,at) (defdevreg toy-dev ,(intern (format nil "~A-HI" name)) ,(+ at 4))))
(def-pair wide #x10)
(define-device-access toy-dev)
(defdevice toy-dev :size 4 :width 8)
(defdevreg toy-dev later 0)
(defcommands card :width 8 :items *items* :word *word* :left *left* :answers *reply* :doc "the card's")
(definsn card read "01010010" (:doc "one block") (:then #xFF (:times 2 (card-put v)) (:end (card-done))))
(definsn card stop "01010000")
(define-commands card :item card-item)
(define-machine-sound toy-sound (:clock 3200000) (:chips (psg beep :div 2)) (:frames 48000) (:mix (+ psg)) (:hums 1))
(deflayers toy-picture "the picture" (:size 256 192) (:beam 32 (p0 1)) (:pairs hit t (p0 back) nil (back p0)) (:layer back (:colour (pixel x y))) (:mix (mix back)))
(define-layer-rows toy-rows isa.beta_pic:picture (:now 256 192) (vram i (aref *vram* i) :page 256 :marks *vmarks* :copies 64))
(define-step toy-step (32 a b) (logxor a b))
(define-kernel toy-kernel (x y) (toy-step x y))
(defunit toy-unit :isa isa.toycpu::toycpu :step (toy-step) :memory ((#x1000 #x100 :ram)) :clock *now* :window 1024)
(defspace toy-space (:bits 32 :page #x1000) (code #x400000 #x10000 :fixed) (heap nil #x100000 :ours :align #x10000))
EOF
cp -r "$src/sys/toy" "$tmp/toy"
out="$tmp/site/manual/xspe-machines"
mkdir -p "$out/../xspe/toycpu" "$out/../xspe-hooks" "$out/../xspe-progress"
for p in "$tmp/site" "$out/../xspe" "$out/../xspe/toycpu" "$out/../xspe-hooks" "$out/../xspe-progress"; do
    printf '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>x</title></head><body></body></html>\n' > "$p/index.html"
done
python3 tools/gen-xspe-machines.py "$tmp/xspe" "$out" > "$tmp/log" 2>&1 || { cat "$tmp/log"; fail "not status 0"; }
grep -q '^gen-xspe-machines: 1 machines, 3 shared parts: 6 address maps of 12 rows, 3 devices of 9 registers, 1 sets of commands' "$tmp/log" ||
    { cat "$tmp/log"; fail "not 6 maps of 12 rows, 3 devices of 9 registers"; }
toy="$out/toy/index.html"
# has WHAT: the page has it, its markup taken out and its spaces made one
has() { python3 - "$1" "$2" <<'EOF'
import html, re, sys
text = open(sys.argv[1], encoding='utf-8').read()
text = re.sub(r'</t[dh]>', '|', text)
text = ' '.join(html.unescape(re.sub(r'<[^>]*>', '', text)).split())
sys.exit(0 if sys.argv[2] in text else 1)
EOF
}
t() { has "$toy" "$1" || { [ -n "$KEEP" ] && echo "$tmp"; fail "${2:-no: $1}"; }; }
t 'toy: Toy One'
t 'A board with one <chip>.'
t 'what the processor sees'
t 'Accesses|8, 16 bits, little-endian'
t 'the boot ROM hides the RAM until the latch is set'
t '0x0000..0x00FF|256 bytes|boot|read|ROM +boot+|while (= *latch* 0)|'
t '0x0000..0x7FFF|32 KiB|ram|read, write|RAM +ram+; the same #x2000 bytes again and again8 KiB|'
t '0x9000|1 byte|port|read|the register *port*|' "a constant of the instruction set isn't its value"
t '0x80, wherever A7 = 1, A6 = 0, A0 = 0|32 addresses|vdp|read, write|' "the decoded row"
t '0x0000..0x00FF|256 bytes|boot (if), else ram|ram|' "by address: a ROM takes no write"
t '0x9001..0x9FFF|4095 bytes|nobody|nobody|'
t '0x0100..0x010F|16 bytes|uart|read, write|read: (uart-read off bytes); write: (uart-write off bytes v); about 2 % of the accesses|'
t '0x0000..0x7FFF|' "the width of the CPU's bus"
t 'no wait states| 0x0200..0x02FF|' "the older form's notes"
t 'Address map left'
t 'registers of toy-dev' "the map doesn't lead to its device"
t 'Reached from|io of toy-bus|' "the device doesn't say where it is reached"
t '0x00|ctrl|read, write|#x10|fields|'
t '0x04|status|read|'
t '0x08|mask|read, write|0x0|11:8, 3:0|' "the bits kept"
t '0x20, 0x28, 0x30, 0x38|chan|' "a row of registers"
t '0x14|wide-hi|' "a register that a macro writes"
t '8|irq|what the device set|a 1 clears the bit|'
t '9|halt|the bit|a 1 at bit 10 clears it, at bit 11 sets it; both 1: it is set|'
t '16|go|not this field|a 1 does (toy-start v)|'
t '0x52|read|one block|' "the command's code"
t '1|answers #xFF|2 to 3|answers (card-put v)|after the last|answers (card-done)|'
t '0x50|stop|'
t 'Two at one dot|hit, while t: 0 (p0 back), 2 (back p0)|' "a picture's pairs"
t 'An item is taken by|card-item|'
t 'psg|beep|the machine'"'"'s / 2|100,000|' "the chip's steps a second"
t 'Size|256 x 192 dots|'
t 'Layer rows toy-rows'
t 'Active size|256 x 192|'
t 'vram|i|(aref *vram* i)|page 256, marks *vmarks*, copies 64|'
grep -q 'href="../isa/beta_pic/index.html#picture-picture"' "$toy" || fail "layer-rows didn't resolve ISA package qualifier to isa/beta_pic"
t 'Step toy-step'
t 'Word width|32 bits|'
t 'Kernel toy-kernel'
t 'Steps used|toy-step|'
t 'Unit toy-unit'
t 'Clock|*now*|'
t 'Window, clocks|1024|'
t '0x00400000..0x0040FFFF|64 KiB|code|'
t 'Placed by' && t 'anywhere|1 MiB|heap|the kit|at a multiple of #x10000|'
grep -q 'href="../dev/audio/beep/index.html#device-beep-reg"' "$toy" || fail "no link to the shared chip's registers"
beep="$out/dev/audio/beep/index.html"
has "$beep" 'Square, 2 alike' || fail "the voice's kind"
has "$beep" 'one clock in (aref (beep-period beep) n) passes' || fail "the voice's period"
has "$beep" 'beep-tone|2|square|(aref (beep-period beep) n)|100|' || fail "the chip's table of voices"
has "$beep" 'A clock of each, in this order: beep-tone number 1, beep-noise.' || fail "voices together"
has "$beep" '(the flip-flop)' || fail "a line's comment"
has "$beep" 'In the machines|toy: Toy One|' || fail "the chip's machines"
t 'Device toy-dev (2) dev.lisp:' "a name declared again is another device"
t 'Registers of toy-dev (2)Offset|Register|Access|Reset|Bits written|What| 0x00|later|' "the second device's register"
# nothing dropped without a word: on the page and in the output
t 'not read here: :glows 3'
t 'not read here: :sparkles 2'
t 'not read here: (:hums 1)'
has "$beep" 'not read here: (:sings 3)' || fail "a voice's line not known isn't shown"
for w in ':glows 3' ':sparkles 2' '(:hums 1)' '(:sings 3)' 'def-broken-map'; do
    grep -q -F "$w" "$tmp/log" || { cat "$tmp/log"; fail "$w isn't in the output"; }
done
t 'def-broken-map|sys/toy/mem.lisp:' "a wrapper that can't be expanded isn't listed"
t 'does not show: defnewform (1)'
has "$out/index.html" 'defnewform (1)' || fail "the index doesn't name a form that no page shows"
has "$out/index.html" 'Machines with none of these forms, whose maps and registers are code (1): plain.' || fail "a machine without them"
GITHUB_ACTIONS=true python3 tools/gen-xspe-machines.py "$tmp/xspe" "$tmp/again/xspe-machines" 2>&1 | grep -q '^::warning title=gen-xspe-machines::5 ' ||
    fail "no warning of the run"
python3 tools/check-site.py "$tmp/site" > "$tmp/check" || { cat "$tmp/check"; fail "check-site.py fails the pages"; }
# before the forms are there
python3 tools/gen-xspe-machines.py "$tmp/none" "$tmp/bare/xspe-machines" > "$tmp/log2" 2>&1 || { cat "$tmp/log2"; fail "without the forms: not status 0"; }
has "$tmp/bare/xspe-machines/index.html" 'whose maps and registers are code (1): plain.' || fail "without the forms: the index"
[ "$(ls "$tmp/bare/xspe-machines")" = index.html ] || fail "without the forms: pages"
python3 tools/gen-xspe-machines.py "$tmp/empty" "$tmp/no" > /dev/null 2>&1
[ $? = 1 ] || fail "no src/sys isn't status 1"
# a page is cut by all that stands on it, the tables' heads too (check-site.py's 64 KB)
python3 - "$tmp/cut" <<'EOF' || fail "a page over 64 KB"
import importlib.util, os, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('hooks', 'tools/gen-xspe-hooks.py')
hooks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hooks)
P = hooks.Pages(hooks.Site(sys.argv[1], ''))
P.write('index', 'x', [], '', [('<p>' + 'a' * 25000 + '</p>', '', ['b']) for _ in range(5)])
sizes = [os.path.getsize(os.path.join(sys.argv[1], f)) for f in os.listdir(sys.argv[1])]
sys.exit(not (len(sizes) == 3 and max(sizes) < 65536))
EOF
# the forms of 29 December: a sprite table's :ALONG, a unit of queued items, a unit's register map for a second host, a
# table that a later macro looks things up in, and LOGCOUNT in an expansion
src="$tmp/newer/src"
mkdir -p "$src/sys/toy" "$src/isa/toycpu"
cp "$tmp/xspe/src/isa/toycpu/"* "$src/isa/toycpu/"
echo 'set(XSPE_MACHINE_NAME "Newer")' > "$src/sys/toy/machine.cmake"
cat > "$src/sys/toy/new.lisp" <<'EOF'
(defpackage :sys.toy (:use :cl :core))
(in-package :sys.toy)
(deflayers sprites (:size 64 64) (:sprites s (n 4) (:along cur-x 511 (+ cur-x 16)) (:colour 1)))
(defunit mixer :isa isa.toycpu::toycpu :step (mix-step))
(defunit queue :body run-item :batch-body run-batch :items 64 :batch 8 :arity 2 :worked (= *looked* 0) :role :compute
  :switches 1 :reads (vram) :writes (fb) :pass-op :gfx-raster :pass-item :pixel
  :syncs ((drain :wait-ns 5000 :late-weight 2) (odd :wait-ns 1 :sparkles 3)))
(define-unit-regmap :spu)
(eval-when (:compile-toplevel :load-toplevel :execute)
  (defvar *rows* nil)
  (defun row-of (name) (or (find (symbol-name name) *rows* :key (lambda (r) (symbol-name (first r))) :test #'string=)
                           (error "no row ~A" name))))
(defmacro define-spu-channels (&rest rows)
  `(progn (eval-when (:compile-toplevel :load-toplevel :execute) (setq *rows* ',rows))
          ,@(loop for (name number) in rows collect `(defconstant ,(intern (format nil "+~A+" name)) ,number))))
(define-spu-channels (first-ch 3) (second-ch 4))
(defdevice chan :size #x20 :width 32)
(defmacro def-chan (name) `(defdevreg chan ,name ,(* 4 (second (row-of name)))))
(def-chan second-ch)
(defmacro def-ones () `(progn ,@(loop for d from 1 to 3 when (= (logcount d) 1) collect `(defdevreg chan ,(intern (format nil "ONE-~D" d)) ,(* 4 d)))))
(def-ones)
EOF
new="$tmp/newsite/xspe-machines"
python3 tools/gen-xspe-machines.py "$tmp/newer" "$new" > "$tmp/log3" 2>&1 || { cat "$tmp/log3"; fail "newer forms: not status 0"; }
[ "$(grep -c 'not read: ' "$tmp/log3")" = 1 ] && grep -q 'not read: .*queue: :sparkles 3' "$tmp/log3" ||
    { cat "$tmp/log3"; fail "newer forms: more than the one unknown word is not read"; }
cat "$new"/toy/*.html > "$tmp/newer.html"
n() { has "$tmp/newer.html" "$1" || { [ -n "$KEEP" ] && echo "$tmp"; fail "newer forms: no: $1"; }; }
n 'Goes along the table|cur-x, 0 to 511: 0 before the first entry, then at each (+ cur-x 16)|'
n 'One item|run-item|'
n 'A batch at once|run-batch|'
n 'Items the ring holds|64|'
n 'Items taken at a time, at most|8|'
n 'Words of an item|2|'
n 'An item counts as work when|(= *looked* 0)|'
n 'Placement|:compute|'
n 'Switches in a turn|1|'
n 'Reads|(vram)|'
n 'Writes|(fb)|'
n 'Pass operation|:gfx-raster|'
n 'Work is counted in|:pixel|'
n 'Waited for at|drain: waits 5000 ns, late weighs 2'
n 'not read here: :sparkles 3'
n 'Unit register map spu'
n 'Made for|the instruction set of the unit the kit declares: mixer (isa.toycpu::toycpu)|'
n '0x10|second-ch|'
n '0x04|one-1|'
n '0x08|one-2|'

# many folders: the index is cut into pages under check-site.py's 64 KB
src="$tmp/many/src"
for i in $(seq 1 500); do
    mkdir -p "$src/sys/machine$i"
    echo "set(XSPE_MACHINE_NAME \"A machine with a long enough name, number $i\")" > "$src/sys/machine$i/machine.cmake"
    printf '(defpackage :sys.machine%s (:use :cl :core))\n(in-package :sys.machine%s)\n(defunit u%s :body run)\n' $i $i $i > "$src/sys/machine$i/u.lisp"
done
many="$tmp/manysite/manual/xspe-machines"
mkdir -p "$many/../xspe" "$many/../xspe-hooks" "$many/../xspe-progress"
for p in "$tmp/manysite" "$many/../xspe" "$many/../xspe-hooks" "$many/../xspe-progress"; do
    printf '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>x</title></head><body></body></html>\n' > "$p/index.html"
done
python3 tools/gen-xspe-machines.py "$tmp/many" "$many" > "$tmp/log4" 2>&1 || { tail "$tmp/log4"; fail "many folders: not status 0"; }
[ -f "$many/index-2.html" ] || fail "many folders: the index is one page"
grep -q 'href="machine500/"' "$many"/index*.html || fail "many folders: a row is lost"
python3 tools/check-site.py "$tmp/manysite" > "$tmp/check4" || { head "$tmp/check4"; fail "many folders: check-site.py fails the pages"; }

echo "check-xspe-machines: ok"
