#!/bin/sh
# tools/gen-notes.py makes a few notes written for it (sections, a link between them, a long one to cut) into pages
# tools/check-site.py passes, and lists them on the main page by name, 2 before 10
cd "$(dirname "$0")/.." || exit 1
fail() { echo "check-notes: $*"; exit 1; }

tmp=$(mktemp -d) || exit 1
trap '[ -n "$KEEP" ] || rm -rf "$tmp"' EXIT
mkdir -p "$tmp/dd" "$tmp/site/manual"
cat > "$tmp/dd/0.md" <<'EOF'
# The first note

What it is about, before its sections.

## A start

See [the second](1.md) and [its end](1.md#the-end), and `a <b>`.

## A finish

Done.
EOF
printf '# Two\n\n## The end\n\nBack to [the first](0.md#a-start).\n' > "$tmp/dd/1.md"
printf 'No title of its own.\n' > "$tmp/dd/2.md"
python3 - "$tmp/dd/10.md" <<'EOF'
import sys
out = ['# A long note', '']
for k in range(1, 4):
    out += [f'## Part {k}', ''] + [f'Line {k}.{i}, with some words to fill the page out.' + '\n' for i in range(200)]
open(sys.argv[1], 'w').write('\n'.join(out))
EOF
cp index.html "$tmp/site/"
cp tools/manual/manual.css "$tmp/site/manual/"
python3 tools/gen-notes.py "$tmp/dd" "$tmp/site" >/dev/null || fail "the notes were not made"
python3 tools/check-site.py "$tmp/site" >/dev/null || fail "a page failed check-site.py"
d=$tmp/site/manual/dd
for f in index 0 1 2 10 10/part-2; do [ -f "$d/$f.html" ] || fail "no $f.html"; done
order=$(grep -o 'href="manual/dd/[^"]*"' "$tmp/site/index.html" | sed 's|.*/||; s|"||' | tr '\n' ' ')
[ "$order" = " 0.html 1.html 2.html 10.html " ] || fail "the main page's notes: $order"
grep -q '<!--dev-notes-->' "$tmp/site/index.html" && fail "the marker stays on the main page"
grep -q '<li><a href="#a-start">A start</a></li>' "$d/0.html" || fail "no list of a note's sections"
grep -q '<h2 id="a-finish">A finish</h2>' "$d/0.html" || fail "a section has no id"
grep -q 'href="1.html#the-end"' "$d/0.html" || fail "a link to another note's heading"
grep -q 'href="0.html#a-start"' "$d/1.html" || fail "a link back"
grep -q '<code>a &lt;b&gt;</code>' "$d/0.html" || fail "code is not escaped"
grep -q '<h1>Dev notes: 2</h1>' "$d/2.html" || fail "a note with no title is not named for its file"
grep -q "<li><a href=\"2.html\">2</a></li>" "$d/index.html" || fail "the index names a note with no title"
grep -q 'href="../../manual.css"' "$d/10/part-2.html" || fail "a section's page has the wrong stylesheet"

# no notes: no line on the main page
mkdir -p "$tmp/empty"
cp index.html "$tmp/empty/"
python3 tools/gen-notes.py "$tmp/none" "$tmp/empty" >/dev/null || fail "no dd/: not made"
grep -q 'dev-notes\|manual/dd/' "$tmp/empty/index.html" && fail "no notes, but a line of them"
[ -d tools/__pycache__ ] && fail "a __pycache__ in tools/"
echo "check-notes: passed"
