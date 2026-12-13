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
         progress.svg detail.svg history.svg \
         badge-isas.svg badge-machines.svg badge-functions.svg badge-mame.svg progress.json history.json; do
    [ -f "$out/$f" ] || fail "no $f"
done
if command -v rsvg-convert >/dev/null; then
    [ -f "$out/progress.png" ] && [ -f "$out/detail.png" ] && [ -f "$out/history.png" ] ||
        fail "rsvg-convert is here, but missing PNG"
else
    grep -q 'No PNG this time' "$out/index.html" || fail "no PNG and the page doesn't say so"
fi
grep -q 'bgcolor="#2da44e"' "$out/index.html" || fail "index.html: no pure-HTML square grids"
grep -q '1 sq =' "$out/index.html" "$out/machines.html" "$out/mame.html" && fail "unexpected scaled '1 sq =' label"
grep -q '<img ' "$out/index.html" && fail "index.html: should render directly in HTML, not as an image"
grep -q '<img ' "$out/history.html" && fail "history.html: should render directly in HTML, not as an image"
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
