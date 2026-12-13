#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# tools/progress on its fixture trees (tools/progress/test-progress.py), then tools/gen-progress.py on a small xspe
# made for it, with a git history of two days: every picture and page made, the pages pass tools/check-site.py,
# the history measured once and kept; no xspe is status 1
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-progress: $*"; exit 1; }
python3 tools/progress/test-progress.py >/dev/null || { python3 tools/progress/test-progress.py; fail "test-progress.py"; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
x="$tmp/xspe"
mkdir -p "$x/src/isa/rv64/gen" "$x/src/sys/one/gen"
printf 'list(APPEND XSPE_LISP ${CMAKE_CURRENT_LIST_DIR}/gen/opcodes.lisp ${CMAKE_CURRENT_LIST_DIR}/sem.lisp)\n' \
    > "$x/src/isa/rv64/files.cmake"
printf '(defrvenc add "0" :ext :rv-i) (defrvenc fadd.s "1" :ext :rv-f)\n' > "$x/src/isa/rv64/gen/opcodes.lisp"
printf '(defrv add (set-reg 0 1))\n' > "$x/src/isa/rv64/sem.lisp"
printf 'set(XSPE_MACHINE_CPU rv64)\n' > "$x/src/sys/one/machine.cmake"
printf '(defun machine-boot () 0)\n' > "$x/src/sys/one/main.lisp"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t TZ=UTC
git -C "$x" init -q -b main && git -C "$x" add . &&
    GIT_COMMITTER_DATE=2026-01-01T10:00:00Z git -C "$x" commit -q -m one || fail "git"
printf '(defrv fadd.s (set-reg 0 2))\n' >> "$x/src/isa/rv64/sem.lisp"
git -C "$x" add . && GIT_COMMITTER_DATE=2026-01-02T10:00:00Z git -C "$x" commit -q -m two || fail "git"

out="$tmp/out"
python3 tools/gen-progress.py "$x" "$out" --history "$tmp/history.json" >"$tmp/log" 2>&1 ||
    { cat "$tmp/log"; fail "gen-progress: status $?"; }
for f in index.html isas.html hosts.html machines.html devices.html mame.html history.html about.html \
         progress.svg isas.svg hosts.svg machines.svg devices.svg mame.svg detail.svg history.svg \
         badge-isas.svg badge-machines.svg badge-functions.svg badge-mame.svg progress.json history.json; do
    [ -f "$out/$f" ] || fail "no $f"
done
if command -v rsvg-convert >/dev/null; then
    for p in progress isas hosts machines devices mame detail history; do
        [ -f "$out/$p.png" ] || fail "rsvg-convert is here, but missing $p.png"
    done
else
    grep -q 'No PNG this time' "$out/index.html" || fail "no PNG and the page doesn't say so"
fi
grep -q 'progress.svg' "$out/index.html" || fail "index.html: missing progress.svg link"
grep -q 'isas.svg' "$out/isas.html" || fail "isas.html: missing isas.svg link"
grep -q 'hosts.svg' "$out/hosts.html" || fail "hosts.html: missing hosts.svg link"
grep -q 'machines.svg' "$out/machines.html" || fail "machines.html: missing machines.svg link"
grep -q 'devices.svg' "$out/devices.html" || fail "devices.html: missing devices.svg link"
grep -q 'mame.svg' "$out/mame.html" || fail "mame.html: missing mame.svg link"
grep -q 'history.svg' "$out/history.html" || fail "history.html: missing history.svg link"
grep -q 'green =' "$out/mame.svg" "$out/mame.html" && fail "mame should use colour-swatch legend, not text describing colours"
grep -q 'bgcolor=' "$out/index.html" "$out/mame.html" "$out/history.html" && fail "unexpected HTML bgcolor checkerboard"
grep -q '<tr><td>rv64<td>cpu<td>2<td>2<td>100.00%<td>2' "$out/isas.html" || fail "isas.html: rv64 is not 2/2 in 2 groups"
grep -q 'history 2026-01-02' "$tmp/log" || fail "the history measured no 2026-01-02"
python3 tools/check-site.py "$out" >"$tmp/check" || { cat "$tmp/check"; fail "check-site.py: the pages fail"; }
python3 tools/gen-progress.py "$x" "$tmp/out2" --history "$tmp/history.json" >"$tmp/log2" 2>&1 || fail "second run"
grep -q '^history ' "$tmp/log2" && fail "the second run measured the history again"

mkdir -p "$tmp/empty"
python3 tools/gen-progress.py "$tmp/empty" "$tmp/out3" >/dev/null 2>&1
[ $? = 1 ] || fail "no xspe: not status 1"
find tools -name __pycache__ | grep -q . && fail "a __pycache__ in tools/"
echo "check-progress: OK"
