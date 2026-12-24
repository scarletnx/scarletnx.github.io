#!/bin/sh
# tools/gen-xspe-sys.py makes a few system interfaces written for it (a Horizon service with its schema and body, an
# SVC, an nn hook, PS3 NIDs, a 3DS part it can't read) into pages tools/check-site.py passes; no src/sys is nothing
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-xspe-sys: $*"; exit 1; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
s="$tmp/xspe/src/sys"
mkdir -p "$s/horizon/ipc/gen" "$s/horizon/service" "$s/horizon/gen" "$s/horizon/kernel" "$s/horizon/nn/gen" \
    "$s/ps3/lv2" "$s/ctr/service" "$tmp/empty/src/isa"
cat > "$s/horizon/service/demo.swipc" <<'EOF'
# SPDX-License-Identifier: GPL-3.0-or-later
# the demo service's interface
interface nn::demo::IDemo is demo:u {
    # gets a value
    [0] GetValue(u32 key) -> u64 value;
    @stub [1] Reset();
}
EOF
cat > "$s/horizon/ipc/gen/ifaces.lisp" <<'EOF'
(in-package :sys.horizon.ipc)
(defipc-interface "nn::demo::IDemo"
  :services (("demo:u" #x753A6F6D6564))
  :fallback "stub_ok"
  :commands
  ((0 get-value "GetValue" :stub 0 :unsorted 0
    :pid 0 :na 0 :nb 0 :nx 0 :ncopy 0 :in-objs 0 :in-size 4 :tipc-in-size 4 :out-size 8
    :args (
     (key "key" :in :int :size 4 :offset 0 :tipc-offset 0 :signed 0)
     (value "value" :out :int :size 8 :offset 0 :signed 0)))
   (1 reset "Reset" :stub 1 :unsorted 0
    :pid 0 :na 0 :nb 0 :nx 0 :ncopy 0 :in-objs 0 :in-size 0 :tipc-in-size 0 :out-size 0
    :args ())))
EOF
printf '(in-package :sys.horizon)\n\n(defservice demo "nn::demo::IDemo"\n  (get-value\n   (setq value (+ key 1))\n   0))\n' \
    > "$s/horizon/service/demo.lisp"
cat > "$s/horizon/gen/svc.lisp" <<'EOF'
(defsvc-decl #x0B sleep-thread "SleepThread" :flags () :ret "void" :ret64 () :ret32 ()
  :args ((ns "int64_t" :in (0) (0 1))))
EOF
printf '(defsvc sleep-thread\n  (sched-sleep ns))\n' > "$s/horizon/kernel/thread.lisp"
cat > "$s/horizon/nn/gen/hooks.lisp" <<'EOF'
(defhook-family os-sync)
(defhook-decl "_ZN2nn2os11SleepThreadENS_8TimeSpanE"
  :family os-sync :handler os-sleep-thread :ret :void
  :args ((ns :i64))
  :key :any :lo #x000000 :hi #xFFFFFFFF :layouts () :pure 0 :check nil :pattern 0 :a32 0 :line 280)
EOF
printf '(defhook os-sleep-thread (ns) (sleep-ns ns))\n' > "$s/horizon/nn/os.lisp"
cat > "$s/ps3/lv2/nid.lisp" <<'EOF'
(eval-when (:compile-toplevel :load-toplevel :execute)
  (defparameter *nid-suffix*
    '(#x67 #x59 #x65 #x99 #x04 #x25 #x04 #x90 #x56 #x64 #x27 #x49 #x94 #x89 #x74 #x1A)
    "The 16 octets appended to a symbol name before hashing it into a NID."))
EOF
cat > "$s/ps3/lv2/prx.lisp" <<'EOF'
(defhle "sysPrxForUser" "sys_initialize_tls" ((tid u64) (addr u32))
  (tls-init tid addr))
(defhle "sysPrxForUser" "sys_time_get_system_time" () (:returns u64) 0)
(defhle-todo "sysPrxForUser" "_sys_strcat" (#x12345678 "unnamed"))
(deflv2 1 "sys_process_getpid" () 1)
(deflv2 "sys_fs_read" ; fd nread
  (fs-read fd nread))
(deflv2-todo (3 "sys_process_exit3"))
EOF
mkdir -p "$s/../os/lv2" "$s/nx/nvn"
printf '(in-package :os.lv2)\n(defsvc-decl 802 sys-fs-read "sys_fs_read" :ret s32 :args ((fd u32) (nread (out u64))))\n' \
    > "$s/../os/lv2/svc.lisp"
cat > "$s/nx/nvn/hooks.lisp" <<'EOF'
;;;; UNVERIFIED: as they stand
(in-package :sys.nx.nvn)
(defnvn-type nvn-stage :hook :i32 :kind :enum :c "NVNshaderStage" :values (("VERTEX" #x0)))
(defhook-decl "nvnBind" :family cmd :handler bind :ret :void :args ((stage :i32)) :nvn-ret nvn-void
  :nvn-args (nvn-stage) :key :any)
EOF
printf 'interface snx::ctr::srv is srv: {\n    [1] RegisterClient(pid process);\n}\n' > "$s/ctr/service/srv.swipc"
printf '(defctr-service "snx::ctr::srv" register-client\n' > "$s/ctr/service/bad.lisp"

driver='
import importlib.util, os, sys
sys.dont_write_bytecode = True
def load(name, f):
    s = importlib.util.spec_from_file_location(name, os.path.join("tools", f)); m = importlib.util.module_from_spec(s)
    sys.modules[name] = m; s.loader.exec_module(m); return m
gx, sysgen = load("gen_xspe", "gen-xspe.py"), load("gen_xspe_sys", "gen-xspe-sys.py")
rows, failed = sysgen.build(gx.Site(sys.argv[2], ""), sys.argv[1])
for r in rows: print("row", *r, sep="\t")
print("failed", *failed)
'
python3 -c "$driver" "$tmp/xspe" "$tmp/site/manual/xspe" > "$tmp/log" 2>&1 || { cat "$tmp/log"; fail "the driver failed"; }
out="$tmp/site/manual/xspe/sys"
grep -q '^failed ctr/ipc$' "$tmp/log" || { cat "$tmp/log"; fail "the 3DS part isn't the one failed"; }
grep -q 'gen-xspe: src/sys ctr/ipc' "$tmp/log" || fail "the failure isn't told"
grep -q 'Not made this time' "$out/ctr/ipc/index.html" || fail "no page in the 3DS part's place"
grep -q 'row	sys/horizon/ipc/	Horizon IPC	2	' "$tmp/log" || { cat "$tmp/log"; fail "Horizon IPC isn't 2 commands"; }
grep -q 'href="horizon/ipc/">Horizon IPC</a>' "$out/index.html" || fail "the index doesn't list Horizon IPC"
page="$out/horizon/ipc/demo.html"
[ -f "$page" ] || fail "no demo.html"
grep -q 'Services <code>demo:u</code>' "$page" || fail "the service's name isn't shown"
grep -q 'gets a value' "$page" || fail "the schema's comment isn't shown"
grep -q 'demo.lisp#L4">demo.lisp:4</a>' "$page" || fail "GetValue's body isn't linked at its line"
grep -q 'No body: a <code>@stub</code>' "$page" || fail "Reset isn't a stub"
grep -q 'offset 0 (TIPC 0); 4 bytes' "$page" || fail "key's place isn't shown"
grep -q '<td>0x0B</td><td>SleepThread' "$out/horizon/svc/index.html" || fail "no SVC 0x0B"
grep -q 'X0 / R0, R1' "$out/horizon/svc/index.html" || fail "the SVC's registers aren't shown"
grep -q 'thread.lisp:1' "$out/horizon/svc/index.html" || fail "the SVC's body isn't linked"
grep -q 'nn::os::SleepThread(nn::TimeSpan)' "$out/horizon/nn/os-sync.html" || fail "the hook isn't demangled"
grep -q 'os.lisp#L1">body' "$out/horizon/nn/os-sync.html" || fail "the hook's body isn't linked"
grep -q '<code>void (i64 ns)</code>' "$out/horizon/nn/os-sync.html" || fail "the hook has no prototype"
nvn="$out/nx/nvn"
grep -q '<code>void (<a href="types.html#nvn-stage">NVNshaderStage</a> stage)</code>' "$nvn/cmd.html" ||
    fail "NVN's types aren't by name"
grep -q '<li><code>VERTEX</code> 0x0</li>' "$nvn/types.html" || fail "an enum's values aren't shown"
for p in index cmd; do grep -q '<b>Unverified</b>' "$nvn/$p.html" || fail "NVN's $p page doesn't say unverified"; done
nid="$out/ps3/nid/sysPrxForUser.html"
grep -q '<td>0x744680A2</td><td><code>sys_initialize_tls</code>' "$nid" || fail "sys_initialize_tls's NID isn't COMPUTE-NID's"
grep -q '<td>0x12345678</td><td><code>unnamed</code>' "$nid" || fail "a todo's own NID isn't kept"
grep -q 'sys_time_get_system_time.*answers 0' "$nid" || fail "a one-value body isn't a stub"
grep -q 'todo: known, no body' "$nid" || fail "no todo"
grep -q '<td>3</td><td><code>sys_process_exit3</code>' "$out/ps3/nid/lv2.html" || fail "no lv2 syscall 3"
grep -q '<td>802</td><td><code>sys_fs_read</code>' "$out/ps3/nid/lv2.html" || fail "a DEFLV2 by name has no number"
cp tools/manual/manual.css "$tmp/site/manual/" 2>/dev/null
python3 tools/check-site.py "$tmp/site" > "$tmp/check" || { cat "$tmp/check"; fail "check-site.py fails the pages"; }
# valid 3DS defctr-command (prototype) and defctr-raw-command forms
rm -f "$s/ctr/service/bad.lisp"
cat > "$s/ctr/service/hid.lisp" <<'EOF'
(defctr-interface "snx::ctr::hid" :services ("hid:USER") :commands ())
(defctr-command "snx::ctr::hid" #xA "GetIPCHandles"
  :outs ((count u32))
  :out-handles ((memory copy))
  0)
(defctr-raw-command "snx::ctr::hid" #x10 (1 0) 0)
EOF
python3 -c "$driver" "$tmp/xspe" "$tmp/site3/manual/xspe" > "$tmp/log3" 2>&1 || { cat "$tmp/log3"; fail "valid ctr driver failed"; }
[ "$(grep '^failed' "$tmp/log3")" = "failed" ] || { cat "$tmp/log3"; fail "valid ctr/ipc failed"; }
grep -q 'GetIPCHandles' "$tmp/site3/manual/xspe/sys/ctr/ipc/hid_USER.html" || fail "defctr-command missing"
grep -q 'response 0x00100040' "$tmp/site3/manual/xspe/sys/ctr/ipc/hid_USER.html" || fail "defctr-raw-command header missing"
cp tools/manual/manual.css "$tmp/site3/manual/" 2>/dev/null
python3 tools/check-site.py "$tmp/site3" > "$tmp/check3" || { cat "$tmp/check3"; fail "check-site.py fails valid ctr pages"; }
python3 -c "$driver" "$tmp/empty" "$tmp/site2/manual/xspe" > "$tmp/log2" 2>&1 || { cat "$tmp/log2"; fail "no src/sys fails"; }
[ "$(cat "$tmp/log2")" = "failed" ] || { cat "$tmp/log2"; fail "no src/sys isn't ([], [])"; }
echo "check-xspe-sys: ok"
