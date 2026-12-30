#!/bin/sh
# tools/check-site.py passes the site as it is and names every failure of a page made of them
cd "$(dirname "$0")/.." || exit 1
python3 tools/check-site.py || exit 1
out=$(python3 tools/check-site.py tests/pages/bad.html) && { echo "bad.html passed"; exit 1; }
for what in 'onload attribute' '<style>' 'style attribute' 'stylesheet' '<script>' 'javascript: link' '<canvas>' '<video>'; do
    case "$out" in *"$what"*) ;; *) echo "bad.html: no failure for $what"; exit 1 ;; esac
done
head -c 17000 /dev/zero | tr '\0' 'x' > tests/pages/big.html
python3 tools/check-site.py tests/pages/big.html | grep -q 'over 16384' || { echo "a 17000-byte page passed"; rm -f tests/pages/big.html; exit 1; }
rm -f tests/pages/big.html
# the book (manual/cs-book/): MathJax, figures and its stylesheet, 64 KB pages, and no more
python3 tools/check-site.py tests/pages/manual/cs-book/ok.html >/dev/null || { echo "cs-book/ok.html failed"; exit 1; }
out=$(python3 tools/check-site.py tests/pages/manual/cs-book/bad.html) && { echo "cs-book/bad.html passed"; exit 1; }
for what in 'stylesheet other than book.css' 'script from https://example.com' '<canvas>' 'style attribute'; do
    case "$out" in *"$what"*) ;; *) echo "cs-book/bad.html: no failure for $what"; exit 1 ;; esac
done
big=tests/pages/manual/cs-book/big.html
head -c 60000 /dev/zero | tr '\0' 'x' > $big
python3 tools/check-site.py $big >/dev/null || { echo "a 60000-byte page of the book failed"; rm -f $big; exit 1; }
head -c 66000 /dev/zero | tr '\0' 'x' > $big
python3 tools/check-site.py $big | grep -q 'over 65536' || { echo "a 66000-byte page of the book passed"; rm -f $big; exit 1; }
rm -f $big
# the driver bugs' page has 128 KB of its own; another manual's page has 16
tmpd=$(mktemp -d) || exit 1
mkdir -p "$tmpd/manual/driver-bugs" "$tmpd/manual/other"
python3 -c 'import sys; open(sys.argv[1], "w").write("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>x</title></head><body><p>" + "x" * 60000 + "</p></body></html>")' "$tmpd/manual/driver-bugs/index.html"
cp "$tmpd/manual/driver-bugs/index.html" "$tmpd/manual/other/index.html"
out=$(python3 tools/check-site.py "$tmpd")
case "$out" in *driver-bugs*) rm -rf "$tmpd"; echo "manual/driver-bugs: 60 KB refused"; exit 1 ;; esac
case "$out" in *other/index.html*) ;; *) rm -rf "$tmpd"; echo "manual/other: 60 KB passed"; exit 1 ;; esac
rm -rf "$tmpd"
# Pencil (manual/pencil/): styles.css, app.js and inline svg allowed, HTML capped at 16 KB, no inline style/script or external script
tmpp=$(mktemp -d) || exit 1
mkdir -p "$tmpp/manual/pencil"
cat > "$tmpp/manual/pencil/index.html" <<'EOF'
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Pencil</title><link rel="stylesheet" href="styles.css"></head><body><svg width="10" height="10"></svg><script type="module" src="app.js"></script></body></html>
EOF
printf 'body{}\n' > "$tmpp/manual/pencil/styles.css"
printf 'export {};\n' > "$tmpp/manual/pencil/app.js"
python3 tools/check-site.py "$tmpp" >/dev/null || { rm -rf "$tmpp"; echo "manual/pencil ok failed"; exit 1; }
cat > "$tmpp/manual/pencil/bad.html" <<'EOF'
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Bad</title><link rel="stylesheet" href="other.css"></head><body style="color:red"><canvas></canvas><script src="https://example.com/a.js"></script></body></html>
EOF
out=$(python3 tools/check-site.py "$tmpp/manual/pencil/bad.html") && { rm -rf "$tmpp"; echo "manual/pencil/bad.html passed"; exit 1; }
for what in 'stylesheet other than styles.css' 'style attribute' '<canvas>' 'script from https://example.com'; do
    case "$out" in *"$what"*) ;; *) rm -rf "$tmpp"; echo "manual/pencil/bad.html: no failure for $what"; exit 1 ;; esac
done
rm -rf "$tmpp"
echo "check-site: passed"
