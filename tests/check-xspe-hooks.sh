#!/bin/sh
# tools/gen-xspe-hooks.py reads the hooks of a few systems written for it (the PS1 BIOS's DEFBIOS, Horizon's DEFHOOK
# with a body, sharing one and with none, the Orbis HLE's DEFHLE, a wrapper of it and DEFHLE-TODO, a win32 DLL) into
# pages tools/check-site.py passes, with each status the forms say; a wrapper it can't expand and a declaring macro
# it doesn't read are listed; the prototypes, NVN's and win32's types by name; no src/sys is status 1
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
grep -q '<code>memcpy</code></td><td>A0h t1=0x2A</td><td><code>u32 (u32 a0, u32 a1, u32 a2)</code></td><td>implemented' \
    "$bios/A0h.html" || fail "memcpy isn't A0h 2A, its prototype, implemented"
grep -q '<code>putchar</code></td><td>B0h t1=0x3D 0x3E</td><td><code>u32 (u32 a0)</code></td><td>stub: answers 0' \
    "$bios/B0h.html" || fail "putchar isn't a stub of two numbers"
grep -q 'ChangeClearRCnt</code></td><td>C0h t1=0x0A</td><td>.*</td><td>stub: answers nothing' "$bios/C0h.html" ||
    fail "(ret-void) isn't a stub"
grep -q 'address (t1), thunk' "$bios/A0h.html" || fail "the BIOS's way isn't shown"
nn="$out/horizon-nn"
grep -q 'nn::os::SleepThread(nn::TimeSpan)' "$nn/os-sync.html" || fail "the hook isn't demangled"
grep -q 'implemented: os-sleep-thread.s body (os.lisp:2)' "$nn/os-sync.html" || fail "a hook sharing a body isn't its"
grep -q 'the program.*s own code runs' "$nn/sync.html" || fail "a hook with no body isn't no HLE"
o="$out/orbis"
grep -q 'sceKernelUsleep</code></td><td><code>1jfXLRVzisc</code></td><td><code>i32 (u32 us)</code></td><td>implemented' "$o/libkernel.html" ||
    fail "sceKernelUsleep's NID isn't 1jfXLRVzisc"
grep -q 'sceKernelIsNeoMode</code>.*stub: answers 0' "$o/libkernel.html" || fail "a (params) 0 body isn't a stub"
grep -q '<code>_open</code>' "$o/libkernel.html" || fail "the wrapper isn't expanded"
grep -q 'sceNetTerm</code>.*todo' "$o/libSceNet.html" || fail "no todo"
grep -q '<code>defbroken</code>' "$o/index.html" || fail "a wrapper that can't be expanded isn't listed"
w="$out/win32/demo.dll.html"
grep -q 'DemoOpen</code></td><td>1</td><td><code>i32 (addr name)</code></td><td>implemented' "$w" ||
    fail "DemoOpen isn't implemented"
grep -q 'DemoDebug</code></td><td></td><td>not declared</td><td>stub: DEFWIN32-STUB' "$w" || fail "DemoDebug isn't a stub"
grep -q '<h2>No HLE</h2><p>cdecl.</p>' "$w" &&
    grep -q '<td><code>DemoClose</code></td><td>2</td><td><code>i32 (u32 h)</code>' "$w" || fail "DemoClose isn't no HLE"
[ -e "$out/win32/types.html" ] && fail "a page of types, and no type is named"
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
# The types that a platform's prototypes name, by its own keys and table: NVN's (the whole spelling in :c, enums with
# their values, a file that says it is unverified) and win32's (the words in :c, the stars in :pointers); a symbol in
# no table, and a platform whose spelling nobody has told the generator of
t="$tmp/typed/src"
mkdir -p "$t/sys/nx/nvn" "$t/os/win32/dll" "$t/os/newos" "$t/os/lv2" "$t/sys/ps3/lv2" "$t/os/xbox/gen"
cat > "$t/sys/nx/nvn/types.lisp" <<'EOF'
;;;; types.lisp - the NVN types
;;;;
;;;; UNVERIFIED (2026-12-23): taken over
;;;; as they stand.
;;;;
;;;; Another paragraph.

(in-package :sys.nx.nvn)
(defnvn-type nvn-stage :hook :i32 :kind :enum :c "NVNshaderStage" :underlying "s32"
  :values (("VERTEX" #x0)
           ("ALL" #x7FFFFFFF)))
(defnvn-type nvn-const-buf*const* :hook :addr :kind :pointer :c "const NVNbuffer*const*" :pointers 2)
(defnvn-type nvn-void :hook :void :kind :void :c "void")
EOF
cat > "$t/sys/nx/nvn/hooks.lisp" <<'EOF'
(in-package :sys.nx.nvn)
(defhook bind "nvnBind" :family cmd :ret :void :args ((first-buf :addr) (stage :i32))
  :nvn-ret nvn-void :nvn-args (nvn-const-buf*const* nvn-stage)
  (bind-it first-buf stage))
(defhook newer "nvnNewer" :family cmd :ret :void :args ((b :addr)) (newer b))
EOF
cat > "$t/os/win32/types.lisp" <<'EOF'
(in-package :os.win32)
(defwin32-type win-hwnd :hook :addr :kind :handle :c "HWND")
(defwin32-type win-struct-tm* :hook :addr :kind :pointer :c "struct tm" :pointers 1)
(defwin32-type win-char** :hook :addr :kind :pointer :c "char" :pointers 2)
(defwin32-type win-file :hook :u64 :kind :struct :c "FILE_ID")
EOF
cat > "$t/os/win32/dll/demo.lisp" <<'EOF'
(in-package :os.win32)
(defwin32-dll "demo.dll" :path "C:\\Windows\\System32\\demo.dll")
(defwin32-stdcall "Typed" :ret :addr :args ((dir-name :addr) (when :addr) (id :u64)) :variadic 1 :win-ret win-hwnd :win-args (win-char** win-struct-tm* win-file))
(defwin32-stdcall "Half" :ret :addr :args ((f :addr)) :win-ret win-hwnd :win-args (win-function-pointer))
(defwin32-stdcall "Short" :ret :addr :args ((f :addr) (g :i32)) :win-ret win-hwnd :win-args (win-hwnd))
(defwin32-cdecl "Plain" :ret :u64 :args ((ptr1 :addr)))
EOF
cat > "$t/os/lv2/svc.lisp" <<'EOF'
(in-package :os.lv2)
(defsvc-decl 802 sys-fs-read "sys_fs_read" :ret s32 :args ((fd u32) (nread (out u64))))
EOF
cat > "$t/sys/ps3/lv2/nid.lisp" <<'EOF'
(in-package :sys.ps3)
(defparameter *nid-suffix* '(1 2 3) "a suffix")
(deflv2 "sys_fs_read" ; fd nread
  (when (= fd 0) (return-from hle 1))
  (fs-read fd nread))
(deflv2 1 "sys_process_getpid" () 1)
EOF
cat > "$t/os/xbox/gen/exports.lisp" <<'EOF'
(in-package :os.xbox)
(defxdll "xmem.dll" ("XMemFree" 7 :ret :void :args ((address :addr))) ("XMemPeek" nil :ret :i32 :args ()))
(defxhle "xmem.dll" "XMemFree" (mem-free address))
EOF
mkdir -p "$t/os/ps1/bios"
cat > "$t/os/ps1/svc.lisp" <<'EOF'
(in-package :os.ps1)
(defsvc-decl #x001 sys-enter-critical-section "EnterCriticalSection" :ret :u32 :args ())
(defsvc-decl #x002 sys-exit-critical-section "ExitCriticalSection" :ret :void :args ())
(defsvc-decl #xA00 a-open "open" :ret :u32 :args ((a0 :u32) (a1 :u32)))
(defsvc-decl #xA01 a-lseek "lseek" :ret :u32 :args ((a0 :u32) (a1 :u32) (a2 :u32)))
(defsvc-decl #xA06 a-exit "exit" :ret :void :args ((a0 :u32)))
(defsvc-decl #xA3A a-exit-2 "exit" :ret :void :args ((a0 :u32)))
EOF
cat > "$t/os/ps1/bios/calls.lisp" <<'EOF'
(in-package :os.ps1)
(defbios :a "open" (ret (bios-open a0 a1)))
(defbios :a "exit" (ret-void))
(defps1-sc "EnterCriticalSection" (ret 1))
EOF
python3 tools/gen-xspe-hooks.py "$tmp/typed" "$tmp/site3/manual/xspe-hooks" > "$tmp/log3" 2>&1 ||
    { cat "$tmp/log3"; fail "typed declarations"; }
grep -q '; 16 prototypes, 2 with the types. names$' "$tmp/log3" || { cat "$tmp/log3"; fail "not 16 prototypes, 2 typed"; }
o="$tmp/site3/manual/xspe-hooks"
n="$o/horizon-nvn"
grep -q '<code><a[^>]*>' "$n/cmd.html" && fail "void is linked"
sed 's/<a [^>]*>//g; s/<.a>//g' "$n/cmd.html" > "$tmp/cmd"
grep -q 'nvnBind</code></td><td></td><td><code>void (const NVNbuffer\*const\* first_buf, NVNshaderStage stage)</code>' \
    "$tmp/cmd" || fail "nvnBind hasn't its types by name"
grep -q 'nvnNewer</code></td><td></td><td><code>void (addr b)</code>' "$tmp/cmd" || fail "nvnNewer hasn't its ABI class"
grep -q 'href="types.html#nvn-stage">NVNshaderStage</a> stage' "$n/cmd.html" || fail "the enum isn't linked"
grep -q '<tr id="nvn-stage"><td><code>NVNshaderStage</code></td><td>enum</td><td>i32</td>' "$n/types.html" &&
    grep -q '<li><code>ALL</code> 0x7FFFFFFF</li>' "$n/types.html" || fail "the enum's values aren't shown"
for p in index cmd; do grep -q '<b>Unverified</b>' "$n/$p.html" || fail "NVN's $p page doesn't say unverified"; done
grep -q '<b>UNVERIFIED (2026-12-23): taken over as they stand.</b>' "$n/types.html" || fail "what is unverified isn't said"
w="$o/win32"
grep -q 'nverified' "$w/demo.dll.html" && fail "win32's types are said unverified"
sed 's/<a [^>]*>//g; s/<.a>//g' "$w/demo.dll.html" > "$tmp/demo"
grep -q 'Typed</code></td><td></td><td><code>HWND (char\*\* dir_name, struct tm\* when, FILE_ID id, ...)</code>' "$tmp/demo" ||
    fail "Typed hasn't its types by name"
grep -q 'Half</code></td><td></td><td><code>HWND (addr f)</code>' "$tmp/demo" || fail "a type in no table isn't its ABI class"
grep -q 'Short</code></td><td></td><td><code>addr (addr f, i32 g)</code>' "$tmp/demo" || fail "types of another count are used"
grep -q 'Plain</code> (cdecl)</td><td></td><td><code>u64 (addr ptr1)</code>' "$tmp/demo" || fail "Plain hasn't its ABI classes"
grep -q '<code>win-function-pointer</code> (1)' "$w/types.html" || fail "a type in no table isn't listed"
grep -q '<code>:win-args of 1 types for 2 arguments</code> (1)' "$w/types.html" || fail "types of another count aren't listed"
grep -q '<tr id="win-hwnd"><td><code>HWND</code></td><td>handle</td><td>addr</td></tr>' "$w/types.html" || fail "no handle"
grep -q 'sys_fs_read</code></td><td>sc r11=802</td><td><code>s32 (u32 fd, out u64 nread)</code></td><td>implemented' \
    "$o/ps3/lv2_syscalls.html" || fail "a DEFLV2 by name isn't its declaration's number and prototype"
grep -q 'XMemFree</code></td><td>7</td><td><code>void (addr address)</code></td><td>implemented' "$o/xsx/xmem.dll.html" ||
    fail "an Xbox Series hook hasn't the export table's prototype"
grep -q 'open</code></td><td>A0h t1=0x00</td><td><code>u32 (u32 a0, u32 a1)</code></td><td>implemented' "$o/ps1-bios/A0h.html" ||
    fail "a modern DEFBIOS by name isn't its svc.lisp declaration's number and prototype"
grep -q 'exit</code></td><td>A0h t1=0x06' "$o/ps1-bios/A0h.html" && grep -q 'exit</code></td><td>A0h t1=0x3A' "$o/ps1-bios/A0h.html" ||
    fail "duplicate PS1 (table, name) vectors weren't both emitted"
grep -q 'lseek</code></td><td>A0h t1=0x01</td><td><code>u32 (u32 a0, u32 a1, u32 a2)</code>' "$o/ps1-bios/A0h.html" ||
    fail "an unimplemented PS1 svc.lisp entry isn't listed under No HLE"
grep -q 'EnterCriticalSection</code></td><td>SYS r4=0x01</td><td><code>u32 ()</code></td><td>stub: answers 1' "$o/ps1-bios/SYS.html" ||
    fail "DEFPS1-SC isn't read"
grep -q 'in svc.lisp, no DEFPS1-SC' "$o/ps1-bios/SYS.html" ||
    fail "an unimplemented SYS entry doesn't say no DEFPS1-SC"
python3 tools/check-site.py "$tmp/site3" > "$tmp/check3" || { cat "$tmp/check3"; fail "check-site.py fails the typed pages"; }
python3 - "$o" <<'EOF' || fail "a link to a type goes nowhere"
import glob, re, sys
for page in glob.glob(sys.argv[1] + '/*/*.html'):
    for to, sym in re.findall(r'href="(types[^"#]*)#([^"]*)"', open(page).read()):
        assert f'id="{sym}"' in open(page.rsplit('/', 1)[0] + '/' + to).read(), (page, to, sym)
EOF
python3 tools/gen-xspe-hooks.py "$tmp/empty" "$tmp/site2/manual/xspe-hooks" > "$tmp/log2" 2>&1
[ $? = 1 ] || { cat "$tmp/log2"; fail "no src/sys isn't status 1"; }
echo "check-xspe-hooks: ok"
