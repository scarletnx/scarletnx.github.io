# scarletnx.github.io

The site is plain HTML, so it loads on low-memory devices and old browsers: no JavaScript, no CSS, pages of 16 KB at
most and no element an old browser does not draw. `tools/check-site.py` checks it on every push and pull request.

The repository holds the site's sources; the pages are made from them. `tools/build-site.sh` makes the whole site
into `_site/` (not committed) and checks it, and `.github/workflows/site.yml` runs it on every push and pull request
and deploys it to GitHub Pages from `main`, and again every day for ScarletNX's changes:

```sh
sh tools/build-site.sh ~/ScarletNX _site ~/xspe   # _site/, as Pages serves it
```

`manual/` is the ISA manuals: the ARM instructions ScarletNX recompiles (A64 and AArch32, `manual/`) and the GPU
instructions it translates (Maxwell's SM53, `manual/sm53/`, Ampere's SM86, `manual/sm86/`, the 3DS's PICA200,
`manual/pica/`, and the Vita's USSE, `manual/usse/`), laid out as Arm's reference lays them out (each encoding's
diagram, its decode, the operation, and the shared pseudocode they use), made from ScarletNX's Sail by
`tools/gen-manual.py` (the GPUs' encodings from its `sm53.decode`, `sm86.decode`, `pica.decode` and `usse.decode`),
and the NVN API (`manual/nvn/`): every function of ScarletNX's `nvn.hook` with its signature, doc comment and handler, the types
and enums of its `nvn.h`, each format's Vulkan equivalent (its `vk/format.c`), and what only Switch 2's drivers have
marked, by `tools/manual/nvn-drivers.txt` (the drivers' procedure tables, which `tools/nvn_hash.py --json` reads),
and the 3DS IPC (`manual/3ds-ipc/`): the commands of ScarletNX's `src/3ds/services/*.swipc`, each request's and
response's words as `swipc --ctr`'s dispatcher reads and writes them, with the handler, and the Android API
(`manual/android/`): the Java side of ScarletNX's `src/android/framework` as javadoc reads it, each public and
protected type and member with its declaration, doc comment and the source's groups, and the nn API (`manual/nn/`):
the SDK's and C library's functions ScarletNX hooks (`src/nx/hle/hook/hooks.hook`, `src/nx/nn/*.hook`) by family
and namespace, C++ symbols demangled, with their handlers, and the kernel's SVCs (`src/nx/hle/svc/hos.svc`) in a
table by number with each one's registers in both ABIs, and the driver bugs (`manual/driver-bugs/`): ScarletNX's
`src/common/gpu/vk/extension_bans.txt` as one table that its headers sort (`sort.js`), a page up to 128 KB. It is
the one part with CSS (`manual.css`) and JavaScript (the search, `search.js`: a name, the nearest names, or the
encodings an instruction word matches), from files and small, and its pages read without them. It is made, by the
site's workflow from ScarletNX's `main`, or from a checkout (into `_site/manual/`):

```sh
python3 tools/gen-manual.py ~/ScarletNX
```

`tests/check-manual.sh` makes it from `tests/sail`, a few instructions cut from that Sail.

`manual/snx/` is ScarletNX's documentation, its `docs/` made into pages by `tools/gen-docs.py` from ScarletNX's
`main` (`docs/README.md`, the documents' index, is its first page). A document too long for a 16 KB page is cut at
its sections, then its subsections, then between its blocks, and its links go to the page that has the heading
they name; links out of `docs/` go to the file in ScarletNX's repository at that commit. It reads the Markdown the
documents use (headings, lists, fenced code, GitHub's tables, links, emphasis); other HTML in them is text.
`tests/check-docs.sh` makes a few documents written for it and checks the pages.

`manual/cs-book/` is a book, *From Derivatives to Attention*: mathematics for programmers, from derivatives, ODEs
and integrals to what the paper RefineKV (arXiv:2611.28171) needs (linear algebra, norms and inequalities, convexity,
probability and statistics, floating point, softmax, attention and the KV cache), with C programs where they show something,
and the works it draws on in `refs.html`. Its sources are `book/`: each page's body (`index.html`, `refs.html`, a chapter
`NN-name.html`) and the programs a chapter shows (`NN-name/NAME.c`) beside what they printed (`NAME.out`).
`tools/gen-book.py` makes the pages (into `_site/manual/cs-book/`): it writes each head and the chapters' links to
one another, and puts each program where its chapter has `<!--prog NAME.c-->` (or only its output, `<!--out
NAME.c-->`), after compiling it (C99, no warnings) and running it: what it prints must be its `.out`, which the text
quotes, or the book is not made. A program whose output depends on the machine (a timing, `rand()`, a C library's
last digits) is marked `recorded`: compiled, not run, its `.out` what it printed on the machine the page names.
`tests/check-book.sh` checks the book is made and that a wrong `.out` stops it. Its pages may be 64 KB, have inline
svg figures, and load its stylesheet (`book.css`) and MathJax 3.2.2 from jsDelivr, which typesets their TeX
formulas: `check-site.py` allows these for `manual/cs-book/` only, and `tests/check-site.sh` checks that it does.

`manual/dd/` is the dev notes: writeups of the work, sectioned, one Markdown file each in `dd/` (`0.md`, `1.md`,
...). `tools/gen-notes.py` makes each `dd/NAME.md` the page `manual/dd/NAME.html` (with `tools/gen-docs.py`'s
reader: the same Markdown, a list of the note's `##` sections at its top, a note over 16 KB cut at them, links to
other notes, `1.md#a-section`, to their pages), a page listing them, and the main page's line where its
`<!--dev-notes-->` is, *Dev notes: 0 1 2 ...*, by name (numbers by value, 2 before 10). Adding a note is adding its
file. `tests/check-notes.sh` makes a few notes written for it and checks the pages and the line.

`manual/xspe/` is the xspe models, listed on the main page as *xspe models*: a manual of every instruction set
[xspe](https://github.com/scarletnx/xspe) describes, one per folder of its `src/isa/` (ppc, spu, x86, mips, rv64, vu,
gs, psxgpu, rsx, spirv, vk, sm53, sm86, sm89, a64, a32, m68k, gcn, rdna, i915, adreno...). `tools/gen-xspe.py`
reads the Lisp (and `src/core/`'s macros, which the ISAs' call): each model's page is its `README.md`, its files and
what it could not read with the reason, and each file's pages are its definitions, an instruction's with its
assembler syntax, description, the comment above it, the diagram of its encoding (as xspe's macros build it: an
encoding string, the generated tables of `gen/` with one diagram per row and per CPU model, formats with their
opcodes, register and command fields; a wrapper macro is expanded by a small evaluator of the ISA's own macros;
x86's opcode notation, method addresses and API commands as tables) and its Lisp, with a link to the line in xspe's
repository; the file's other definitions (macros, functions) follow. The diagrams are `gen-manual.py`'s, as the
Maxwell and Ampere manuals draw them. Its pages may be 64 KB (`check-site.py`). The site's workflow makes it from xspe's `main` (`build-site.sh`'s third argument), or from a
checkout:

```sh
python3 tools/gen-xspe.py ~/xspe _site/manual/xspe
```

`tests/check-xspe.sh` makes a few models written for it and checks the diagrams and the pages.

`manual/xspe/sys/` is xspe's system interfaces, from its `src/sys/`, listed on the xspe models' page:
`tools/gen-xspe-sys.py` (which `gen-xspe.py` runs) makes the Switch's services (IPC commands, their layout and
handlers), SVCs, nn and NVN hooks (demangled), the 3DS's services word by word, and the NIDs of the PS3, Vita, PS4,
PS5 and PSP and the Xbox kernel's exports, each with its HLE status. `tests/check-xspe-sys.sh` checks it on a
fixture.

`manual/xspe-hooks/` is xspe's HLE hooks, linked from the main page as *xspe hooks* and from the xspe models' page:
what each system's HLE takes over and how far each is, read by `tools/gen-xspe-hooks.py` from the forms that declare
them, most in the grammar of xspe's `src/core/hook.lisp`: the Switch's nn and NVN hooks (`DEFHOOK`) and SVCs, the PS1
BIOS's functions (`DEFBIOS`, syscall-like: an entry and t1's number), the N64's libultra (`DEFULTRA`), the NIDs of
the Vita, the PS4 and PS5 and the PS3 (with its lv2 syscalls), the PSP's, the Xbox kernel's and the Xbox Series'
exports and the win32 DLLs'. A platform's wrapper macros are expanded as the Lisp expands them (`gen-xspe.py`'s
evaluator), and a macro that declares hooks and that it doesn't read is listed. Each hook is implemented, a stub,
todo or without HLE, as its form says; the index is the counts by system (and `hooks.json`), then a page per system
and per group, up to 64 KB (`check-site.py`). `tests/check-xspe-hooks.sh` checks it on a fixture. The site's
workflow makes it from xspe's `main`, or from a checkout:

```sh
python3 tools/gen-xspe-hooks.py ~/xspe _site/manual/xspe-hooks
```

`manual/xspe-progress/` is xspe's progress map, linked from the main page and the xspe models' page: how far xspe
is, measured from its tree by `tools/gen-progress.py` (its modules in `tools/progress/`, the rule table
`rules.py`): an overview (the ISAs' forms with semantics, the machines' components and known OS functions, as a
treemap of tiles split into cells), a detail map in one picture (every library, interface, module and instruction
group, a cell each), badges, pages of the counts, and a history, one point a day of xspe's `main`. The pictures are
SVG and PNG (`rsvg-convert`, then GraphicsMagick to 64 colours; the workflow installs both, and without them the
pages show the SVGs); the pages are plain and small. The history (`history.json`) is kept between runs in the
Actions cache, keyed by the tool's sources, so a day is measured once: `build-site.sh` reads and writes it where
`XSPE_PROGRESS_HISTORY` says. Its page `about.html` says what each panel counts. `tests/check-progress.sh` checks
the tool on its fixtures and on a small xspe made for it:

```sh
python3 tools/gen-progress.py ~/xspe _site/manual/xspe-progress --history ~/.cache/history.json
```
