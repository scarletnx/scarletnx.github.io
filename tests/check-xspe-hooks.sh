#!/bin/sh
# tools/gen-xspe-hooks.py reads the hooks of a few systems written for it (the PS1 BIOS's DEFBIOS, Horizon's DEFHOOK
# with a body, sharing one and with none, the Orbis HLE's DEFHLE, a wrapper of it and DEFHLE-TODO, a win32 DLL) into
# pages tools/check-site.py passes, with each status the forms say; a wrapper it can't expand and a declaring macro
# it doesn't read are listed; no src/sys is status 1
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-xspe-hooks: $*"; exit 1; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
s="$tmp/xspe/src/sys"
mkdir -p "$s/ps1/bios" "$s/horizon/nn/stubs" "$s/orbis/hle" "$s/win32/dll" "$s/newsys" "$tmp/empty/src/isa"
cat > "$s/ps1/bios/calls.lisp" <<'EOF'
(in-package :sys.ps1.bios)
(defbios :a #x2A "memcpy" :ret :u32 :args ((a0 :u32) (a1 :u32) (a2 :u32))
  (ret (copy-bytes a0 a1 a2)))
(defbios :b (#x3D #x3E) "putchar" :ret :u32 :args ((a0 :u32))
  (ret 0))
(defbios :c #x0A "ChangeClearRCnt" :ret :void :args ((a0 :u32) (a1 :u32))
  (ret-void))
EOF
cat > "$s/horizon/nn/os.lisp" <<'EOF'
(in-package :sys.horizon.nn)
(defhook os-sleep-thread "_ZN2nn2os11SleepThreadENS_8TimeSpanE"
  :family os-sync :ret :void :args ((ns :i64))
  (hook-block cpu ns))
(defhook os-sleep-thread "_ZN2nn2os6detail26TimeoutHelperImplByHorizon5SleepENS_8TimeSpanE"
  :family os-sync :ret :void :args ((ns :i64)))
EOF
cat > "$s/horizon/nn/stubs/sync.lisp" <<'EOF'
(in-package :sys.horizon.nn)
(defhook sync-steady-now "_ZNSt3__16chrono12steady_clock3nowEv"
  :family sync :ret :i64 :args ())
EOF
cat > "$s/orbis/nid.lisp" <<'EOF'
(eval-when (:compile-toplevel :load-toplevel :execute)
  (defparameter *nid-salt*
    '(#x51 #x8D #x64 #xA6 #x35 #xDE #xD8 #xC1 #xE6 #xB0 #x39 #xB1 #xC3 #xE5 #x52 #x30)
    "the 16 octets appended to a symbol's name before hashing it"))
EOF
cat > "$s/orbis/hle/kernel.lisp" <<'EOF'
(in-package :sys.orbis)
(defmacro defposix (names params &body body)
  `(progn ,@(mapcar (lambda (n) `(defhle "libkernel" ,n ,params (posix-ret (progn ,@body)))) names)))
(defmacro defbroken (name)
  `(defhle "libkernel" ,(no-such-function name) () 0))
(defhle "libkernel" "sceKernelUsleep" :ret :i32 :args ((us :u32)) (thread-sleep us))
(defhle "libkernel" "sceKernelIsNeoMode" () 0)
(defposix ("open" "_open") (path flags) (file-open path flags))
(defhle-todo "libSceNet" "sceNetInit" "sceNetTerm")
(defbroken "sceKernelBroken")
EOF
cat > "$s/win32/dll/demo.lisp" <<'EOF'
(in-package :sys.win32)
(defwin32-dll "demo.dll" :path "C:\\Windows\\System32\\demo.dll")
(defwin32-stdcall "DemoOpen" :ordinal 1 :ret :i32 :args ((name :addr)) (demo-open name))
(defwin32-cdecl "DemoClose" :ordinal 2 :ret :i32 :args ((h :u32)))
(defwin32-stub "DemoDebug")
EOF
cat > "$s/newsys/hle.lisp" <<'EOF'
(defmacro defnewhle (name &rest plist)
  (hook-declare name plist)
  nil)
EOF

python3 tools/gen-xspe-hooks.py "$tmp/xspe" "$tmp/site/manual/xspe-hooks" > "$tmp/log" 2>&1 ||
    { cat "$tmp/log"; fail "not status 0"; }
out="$tmp/site/manual/xspe-hooks"
grep -q '^gen-xspe-hooks: 15 hooks, 4 systems, 7 implemented' "$tmp/log" || { cat "$tmp/log"; fail "not 15 hooks, 7 implemented"; }
for p in ps1-bios horizon-nn orbis win32; do
    grep -q "href=\"$p/\"" "$out/index.html" || fail "the index doesn't list $p"
done
grep -q '<code>defnewhle</code>' "$out/index.html" || fail "a declaring macro not read isn't listed"
grep -q 'defposix' "$out/index.html" && fail "a wrapper is listed as not read"
bios="$out/ps1-bios"
grep -q '<code>memcpy</code></td><td>A0h t1=0x2A</td><td>implemented' "$bios/A0h.html" || fail "memcpy isn't A0h 2A, implemented"
grep -q '<code>putchar</code></td><td>B0h t1=0x3D 0x3E</td><td>stub: answers 0' "$bios/B0h.html" ||
    fail "putchar isn't a stub of two numbers"
grep -q 'ChangeClearRCnt</code></td><td>C0h t1=0x0A</td><td>stub: answers nothing' "$bios/C0h.html" ||
    fail "(ret-void) isn't a stub"
grep -q 'address (t1), thunk' "$bios/A0h.html" || fail "the BIOS's way isn't shown"
nn="$out/horizon-nn"
grep -q 'nn::os::SleepThread(nn::TimeSpan)' "$nn/os-sync.html" || fail "the hook isn't demangled"
grep -q 'implemented: os-sleep-thread.s body (os.lisp:2)' "$nn/os-sync.html" || fail "a hook sharing a body isn't its"
grep -q 'the program.*s own code runs' "$nn/sync.html" || fail "a hook with no body isn't no HLE"
o="$out/orbis"
grep -q 'sceKernelUsleep</code></td><td><code>1jfXLRVzisc</code></td><td>implemented' "$o/libkernel.html" ||
    fail "sceKernelUsleep's NID isn't 1jfXLRVzisc"
grep -q 'sceKernelIsNeoMode</code>.*stub: answers 0' "$o/libkernel.html" || fail "a (params) 0 body isn't a stub"
grep -q '<code>_open</code>' "$o/libkernel.html" || fail "the wrapper isn't expanded"
grep -q 'sceNetTerm</code>.*todo' "$o/libSceNet.html" || fail "no todo"
grep -q '<code>defbroken</code>' "$o/index.html" || fail "a wrapper that can't be expanded isn't listed"
w="$out/win32/demo.dll.html"
grep -q 'DemoOpen</code></td><td>1</td><td>implemented' "$w" || fail "DemoOpen isn't implemented"
grep -q 'DemoDebug</code></td><td></td><td>stub: DEFWIN32-STUB' "$w" || fail "DemoDebug isn't a stub"
grep -q '<h2>No HLE</h2><p>cdecl.</p>' "$w" && grep -q '<li><code>DemoClose</code> 2' "$w" || fail "DemoClose isn't no HLE"
python3 -c 'import json, sys; d = json.load(open(sys.argv[1]))["systems"]; assert d["orbis"]["todo"] == 2, d' \
    "$out/hooks.json" || fail "hooks.json's counts"
python3 tools/check-site.py "$tmp/site" > "$tmp/check" || { cat "$tmp/check"; fail "check-site.py fails the pages"; }
# The salt and handlers moved independently. Machine-specific extensions
# still register in the shared package, including grouped, typed TODOs.
mkdir -p "$s/../os/common" "$s/ps5/new"
for file in "$s/orbis/nid.lisp" "$s/orbis/hle/kernel.lisp"; do
    { echo '(in-package :os.orbis)'; cat "$file"; } > "$s/../os/common/${file##*/}"
    rm "$file"
done
echo 'set(XSPE_MACHINE_OS orbis)' > "$s/ps5/machine.cmake"
cat > "$s/ps5/new/entries.lisp" <<'EOF'
(in-package :os.orbis)
(defhle-todo "libTest" "First" :ret :i32 :args ((x :addr)) "Second" :ret :i32 :args ())
EOF
python3 tools/gen-xspe-hooks.py "$tmp/xspe" "$tmp/moved" || fail "moved declarations"
python3 -c 'import json, sys; d = json.load(open(sys.argv[1]))["systems"]; assert d["orbis"]["hooks"] == 6 and d["ps5"]["todo"] == 2, d' \
    "$tmp/moved/hooks.json" || fail "machine and OS ownership"
python3 tools/gen-xspe-hooks.py "$tmp/empty" "$tmp/site2/manual/xspe-hooks" > "$tmp/log2" 2>&1
[ $? = 1 ] || { cat "$tmp/log2"; fail "no src/sys isn't status 1"; }
echo "check-xspe-hooks: ok"
