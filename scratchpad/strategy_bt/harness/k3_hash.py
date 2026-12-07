"""Fingerprint module implementations and their statically imported local sources."""
import ast
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys

from rm3_registry import identify


def source_hash(entry, root, *, search_path=None):
    """Follow Python source imports within the repository, including re-exports."""
    root = Path(root).resolve()
    queue = [Path(entry).resolve()]
    if not queue[0].is_relative_to(root):
        raise ValueError("entry source is outside the repository")
    search = [Path(item).resolve() for item in (sys.path if search_path is None else search_path)]
    excluded = {".venv", ".git", "trading_data"}
    search = [item for item in search if item.is_relative_to(root)
              and not excluded.intersection(item.relative_to(root).parts)]
    sources = {}
    while queue:
        path = queue.pop()
        name = path.relative_to(root).as_posix()
        if name in sources:
            continue
        raw = path.read_bytes()
        sources[name] = sha256(raw).hexdigest()
        for node in ast.walk(ast.parse(raw, filename=name)):
            if isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
                bases = [path.parent, *search]
            elif isinstance(node, ast.ImportFrom):
                prefix = node.module or ""
                imports = [prefix] if prefix else []
                imports += [f"{prefix}.{item.name}".strip(".") for item in node.names]
                bases = ([path.parents[node.level - 1]] if node.level else [path.parent, *search])
            else:
                continue
            for imported in imports:
                parts = imported.split(".")
                for base in bases:
                    stem = base.joinpath(*parts)
                    candidates = [stem.with_suffix(".py"), stem / "__init__.py"]
                    resolved = [p.resolve() for p in candidates]
                    found = [p for p in resolved if p.is_relative_to(root) and p.is_file()]
                    if found:
                        queue.extend(found)
                        queue.extend(p for i in range(1, len(parts))
                                     if (p := (base.joinpath(*parts[:i]) / "__init__.py").resolve())
                                     .is_relative_to(root) and p.is_file())
                        break
    digest = sha256()
    for name, code in sorted(sources.items()):
        digest.update(f"{name}\0{code}\n".encode())
    return digest.hexdigest()


def transitive_tree(tree, root, hashes=None):
    """Replace hashes only on K3's identity copy of a registered tree."""
    hashes = {} if hashes is None else hashes
    module = tree.module
    cls = type(module.implementation)
    path = sys.modules[cls.__module__].__file__
    if path not in hashes:
        hashes[path] = source_hash(path, root)
    digest = sha256(f"{cls.__qualname__}\0{hashes[path]}".encode()).hexdigest()
    return replace(tree, module=replace(module, code_hash=digest),
                   children=tuple((port, transitive_tree(child, root, hashes))
                                  for port, child in tree.children))


def cell_identity(tree, root, data_hash, scenario, versions, hashes=None):
    return identify(transitive_tree(tree, root, hashes), data_hash, scenario, versions)
