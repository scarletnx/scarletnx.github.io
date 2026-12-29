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
gs, psxgpu, rsx, spirv, vk, arm, nvsass, m68k, gcn, rdna, i915, adreno...), plus its built-in Lisp-declared C library
(`src/lib/libc/`, `deflibc`/`defcfun`) and `tools/xcc/` language front ends (C, Rust, C++23) lowered through the shared
IR to `cbc`. `tools/gen-xspe.py`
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
BIOS's functions (`DEFBIOS`, syscall-like: an entry and t1's number), the N64's libultra (`DEFULTRA`), the NIDs of the
Vita, the PS4 and PS5 and the PS3 (with its lv2 syscalls), the PSP's, the Xbox kernel's and the Xbox Series' exports
and the win32 DLLs'. A platform's wrapper macros are expanded as the Lisp expands them (`gen-xspe.py`'s evaluator),
and a macro that declares hooks and that it doesn't read is listed. Each hook is implemented, a stub, todo or without
HLE, as its form says, and shown with its prototype: the types by the names that the platform's own table gives them
(NVN's and win32's, found by the shape of their forms), each linked to the system's page of types with the enums'
values, else their ABI classes. A table that says it is unverified is shown so. The index is the counts by system (and
`hooks.json`), then a page per system and per group, up to 64 KB (`check-site.py`). `tests/check-xspe-hooks.sh` checks
it on a fixture. The site's workflow makes it from xspe's `main`, or from a checkout:

```sh
python3 tools/gen-xspe-hooks.py ~/xspe _site/manual/xspe-hooks
```

`manual/xspe-machines/` is what xspe's sources declare of each machine's hardware, linked from the main page as *xspe
machines*: `tools/gen-xspe-machines.py` reads the forms that the code is made of, by the manuals at the head of the
files that define them. A machine's page (its folder in `src/sys/`) and a shared chip's (`src/dev/`) show the address
maps (`DEFBUSMAP`: address, size, what lies there, when, and who answers each address), the devices' registers
(`DEFDEVICE`, `DEFDEVREG`: offset, access, reset, fields, what a written 1 does), the commands of cards and units
(`DEFCOMMANDS`), the sound chips, their voices and the mix (`DEFSOUNDCHIP`, `DEFVOICE`, `DEFFM`,
`DEFINE-MACHINE-SOUND`), the pictures (`DEFLAYERS`, `DEFINE-LAYER-ROWS`), the unified step kernels (`DEFINE-STEP`,
`DEFINE-KERNEL`: SHA, CRC, GHASH, LZ4, Inflate, Zstandard), the units (`DEFUNIT`) and the address spaces (`DEFSPACE`). A
folder's wrapper macros are expanded. Nothing is dropped without a word: a word of a form that the tool doesn't know
stands on the page as the source has it, marked, and is named on stderr (a warning of the workflow's run); a macro that
can't be expanded is listed with the reason; each page names what else its folder declares, and the index the forms of
`src/core` and `src/lib` that no page shows. Nothing is pinned: a machine is there from the first build after its form is
on xspe's `main`, and one that has none yet is listed as such. `tests/check-xspe-machines.sh` checks it on a fixture.

```sh
python3 tools/gen-xspe-machines.py ~/xspe _site/manual/xspe-machines
```

`manual/xspe-progress/` is xspe's progress tracker, linked from the main page and the xspe models' page: how far
xspe is across every architectural layer, measured live from an xspe tree by `tools/gen-progress.py` and its modules
in `tools/progress/` (Python 3 stdlib only):

- **Plain static HTML + squarified treemap SVGs/PNGs (`< 16 KB` per page, no CSS, no JS, no inline `<svg>`):**
  follows the site's original treemap design — every page embeds its own `.png` (linked to `.svg`, with crisp SVG
  colour-swatch legends): `index.html` (`progress.png`), `isas.html` (`isas.png`, grouped by CPUs/GPUs/APIs/DSPs+VMs),
  `hosts.html` (`hosts.png`), `machines.html` (`machines.png`, grouped by console/handheld/computer/mainframe/OS
  category + active OS HLE + deferred WebKit), `devices.html` (`devices.png`, grouped by `src/dev/` category),
  `mame.html` (`mame.png`, drawing all 43,616 MAME machine sets and 3,418 driver families), `history.html`
  (`history.png`), plus `detail.png`/`detail.svg` and `badge-*.svg`, with plain HTML tables auto-paginated under
  `tools/check-site.py`'s 16 KB cap.
- **Self-maintaining auto-discovery:**
  - *Guest ISAs (`scan.py`, `rules.py`):* uses explicit rules for external tables (Sail, SDM, binutils, Mesa) and
    automatically discovers any new ISA in `src/isa/` via `DEF*ENC`, self-defining `DEF*` macros (with `-refused` /
    `:unread` / `:absent` detection), or opcode dispatch. Incomplete ISAs (`< 100%`) are listed directly on
    `index.html` and link to paginated per-ISA breakdown pages (`isa/<name>[-N].html`) showing every instruction group
    and every exact remaining instruction name.
  - *Host Targets (`hosts.py`):* auto-discovered separately from guest ISAs across four layers — native recompiler
    backends (`src/rec/`), `isel` host tile tables & SAT backends (`src/isel/`), host OS & runtime platforms
    (`tools/ctil/resolute/` + `src/hostisa/`), and host GPU presenters (`src/present/` + `src/files.cmake`).
  - *Core Systems & OS Layers (`machines.py`):* scans both 1-level (`src/sys/<board>/`) and 2-level
    (`src/sys/<family>/<board>/`) machines plus `src/os/<os>/`, classifying real end-to-end maturity (multi-host
    native recomp, x86 native recomp, active interpreter, bring-up/headless, skeleton) and hardware components.
  - *3-state OS HLE & Deferred WebKit (`machines.py`, `progress.py`):* measures **Implemented**, **Stub / Unverified**
    (`:stub t`, trivial `rc-ok`/`+ok+`/`0` stubs, `defhle-todo`), and **Missing** across Horizon (`defipc-command`,
    `defhook`, SVCs), 3DS (`defctr-command`/`defctr-raw-command`), Orbis, PS3 (PRX/LV2), Vita, and Xbox. Browser and
    WebKit runtime libraries not targeted now (`libSceNKWebKit`, `libSceJsc`, `libwebrtc`, etc.) are tracked in their
    own separate **Deferred: WebKit / Browser Engine** category (`machines.html#webkit`) so they do not distort active
    game-facing OS HLE percentages.
  - *Shared Devices (`devices.py`):* auto-discovers 1-level (`src/dev/<chip>/`) and 2-level
    (`src/dev/<category>/<chip>/`) packages grouped by xspe's official categories (`audio`, `video`, `gpu`, `storage`,
    `timer`, `irq`, `io`, `usb`, `input`, `net`, `bus`, `soc`, `mem`, `crypto`, `coproc`, `misc`).
  - *Counted apart (`rules.py` `apart`):* forms outside an ISA's percentage (the graphics API's extension commands,
    GPU instructions with no public source) have a panel, a colour and a count of their own, and stay listed in
    `isa/<name>.html`.
  - *Unverified / untested visibility (`progress.py`):* checks `tests/isa/`, `tests/sys/`, and `tests/dev/` (checked
    out by `.github/workflows/site.yml`) and flags items without standalone test coverage.
  - *Full MAME Oracle catalog (`mame.py`, `tools/progress/mame_catalog.json.gz`):* compact gzipped catalog of all
    MAME driver families and machine sets (parents + clones) extracted from `mamedev/mame`'s `src/mame/mame.lst` and
    driver `#include` headers, cross-linked live against `src/isa/`, `src/dev/`, and active `src/sys/`, paginated by
    category under `mame/<category>[-N].html`. To refresh `mame_catalog.json.gz`, parse `src/mame/mame.lst` and driver
    headers from a clean `mamedev/mame` checkout into the same schema (`source`, `total_drivers`, `total_sets`,
    `total_parents`, `total_clones`, `drivers`) without commercial game titles or local paths.
- **Optional graphics & daily history:** `detail.svg` / `detail.png` (1600 px squarified treemap cell map),
  `history.svg` / `history.png` (daily trend cached via `XSPE_PROGRESS_HISTORY` in Actions cache), and four small
  `badge-*.svg` files for READMEs (`rsvg-convert` + optional GraphicsMagick `gm` when installed).

### Building and testing locally

```sh
# Generate xspe-progress alone (with optional daily history cache)
python3 tools/gen-progress.py ~/xspe _site/manual/xspe-progress --history ~/.cache/history.json

# Run the site's verification suite
sh tests/check-progress.sh     # tools/progress unit tests + end-to-end gen-progress check
sh tests/check-build.sh        # full build-site.sh partial-failure & check-site --drop checks
sh tests/check-site.sh         # check-site.py rule checks (no JS/CSS/inline SVG, <= 16 KB cap)
python3 tools/check-site.py    # validate static HTML in the repository (or pass _site/)
```
