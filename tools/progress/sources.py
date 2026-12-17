# SPDX-License-Identifier: GPL-3.0-or-later
"""Index Lisp source candidates. Readers still parse the actual forms before counting them."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re


class Sources:
    def __init__(self, root):
        root = Path(root)
        self.owners = defaultdict(list)
        self.heads = defaultdict(set)
        self.packages = {}
        self.models = defaultdict(list)
        self.roles = {}
        self.isas = {p.name: 'isa/' + p.name for p in (root / 'isa').glob('*') if p.is_dir()}
        declared = {}
        machines = {p.parent for p in root.rglob('machine.cmake')}
        for path in sorted(root.rglob('*.lisp')):
            rel = path.relative_to(root).as_posix()
            text = path.read_text(encoding='utf8', errors='replace').lower()
            package = re.search(r'(?m)^\s*\(in-package\s+[:#"\']*([\w.-]+)', text)
            parts = package[1].split('.') if package else []
            self.packages[rel] = parts
            # A moved ISA keeps its package and instruction declarations.
            for isa in re.findall(r'(?m)^\s*\(defpackage\s+[:#"]*isa\.([\w-]+)(?=[\s")])', text):
                declared[isa] = path.parent.relative_to(root).as_posix()
            if len(parts) == 2 and parts[0] == 'isa' and re.search(r'(?m)^\s*\(def(?:isa|insn)\s+', text):
                declared.setdefault(parts[1], path.parent.relative_to(root).as_posix())
            # Machine extensions may enter the shared OS package (e.g. PS5 stubs).
            machine = next((d for d in path.parents if d in machines), None)
            if machine:
                owner = machine.name
            elif len(parts) > 1 and parts[0] in ('os', 'sys'):
                owner = parts[1]
            else:
                owner = rel.split('/')[1] if rel.startswith(('os/', 'sys/')) else None
            if owner:
                self.owners[owner].append(rel)
            for head in re.findall(r'(?m)(?:^|\))\s*\((def[\w-]*)', text):
                self.heads[head].add(rel)
            for var in re.findall(r'(?m)^\s*\(defparameter\s+(\*[^\s()]+\*)', text):
                self.heads[var].add(rel)
            for name, options in re.findall(r'(?m)^\s*\(defmodel\s+([\w-]+)\s+([^()]*)', text):
                isa = re.search(r':isa\s+:?([\w-]+)', options)
                role = re.search(r':role\s+:([\w-]+)', options)
                if isa:
                    self.models[isa[1]].append((name, rel))
                    if role:
                        self.roles[isa[1]] = role[1]

        for isa, directory in declared.items():
            if directory.startswith('isa/') and directory.count('/') > 1:
                continue  # a subpackage of a larger ISA
            if isa not in self.isas:
                self.isas[isa] = directory
                if directory.startswith('isa/'):
                    self.isas.pop(directory.split('/')[1], None)

    def files(self, owner, *heads):
        return [p for p in self.owners[owner] if not heads or any(p in self.heads[h] for h in heads)]

    def find(self, owner, head):
        return next(iter(self.files(owner, head)), '')


@lru_cache(maxsize=1)
def index(root):
    return Sources(root)
