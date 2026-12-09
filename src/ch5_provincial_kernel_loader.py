"""Load exact adopted source bytes into a fresh preentry child namespace."""
import hashlib
import importlib.abc
import importlib.util
from pathlib import Path
import sys
from types import ModuleType


class _PinnedSourceLoader(importlib.abc.Loader):
    def __init__(self, path, raw, expected_sha256):
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("SCIENTIFIC_IMPORT_SOURCE_PIN_MISMATCH")
        self.path = Path(path)
        self.raw = raw

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        code = compile(self.raw, str(self.path), "exec", dont_inherit=True, optimize=0)
        exec(code, module.__dict__)


class _PinnedKernelFinder(importlib.abc.MetaPathFinder):
    def __init__(self, modules):
        self.modules = modules

    def find_spec(self, fullname, path=None, target=None):
        entry = self.modules.get(fullname)
        if entry is None:
            return None
        filename, raw, digest = entry
        loader = _PinnedSourceLoader(filename, raw, digest)
        return importlib.util.spec_from_file_location(fullname, filename, loader=loader)


def install_pinned_scientific_sources(kernel):
    """Install before project imports. Canonical names receive the adopted bytes."""
    if type(kernel) is not dict or set(kernel) != {"root", "manifest_sha256", "files", "module_paths"}:
        raise ValueError("EXACT_ADOPTED_KERNEL_CONTRACT_REQUIRED")
    if kernel["manifest_sha256"] != "2a991848fa8346c284f8b5e7f792484767566b248f2602e6df4b700184bd3220":
        raise ValueError("ADOPTED_KERNEL_MANIFEST_REQUIRED")
    root = Path(kernel["root"])
    files, modules = kernel["files"], kernel["module_paths"]
    if (not root.is_absolute() or type(files) is not list or len(files) != 79
            or type(modules) is not dict or len(modules) != 79):
        raise ValueError("EXACT_ADOPTED_79_SOURCE_MAP_REQUIRED")
    rows = {}
    for row in files:
        if type(row) is not dict or set(row) != {"path", "sha256", "byte_count"}:
            raise ValueError("EXACT_ADOPTED_KERNEL_FILE_REQUIRED")
        path = Path(row["path"])
        if not path.is_absolute() or not path.is_relative_to(root) or ".." in path.parts:
            raise ValueError("ADOPTED_SOURCE_OUTSIDE_KERNEL_ROOT")
        for ancestor in (path, *path.parents):
            if ancestor.lstat().st_file_attributes & 1024:
                raise ValueError("ADOPTED_SOURCE_REPARSE_POINT")
        raw = path.read_bytes()
        if (type(row["byte_count"]) is not int or len(raw) != row["byte_count"]
                or hashlib.sha256(raw).hexdigest() != row["sha256"] or str(path) in rows):
            raise ValueError("ADOPTED_KERNEL_FILE_READBACK_MISMATCH")
        rows[str(path)] = (path, raw, row["sha256"])
    if set(modules.values()) != set(rows) or any(type(name) is not str or not name for name in modules):
        raise ValueError("EXACT_ADOPTED_KERNEL_MODULE_TARGETS_REQUIRED")
    if any(name in sys.modules for name in modules):
        raise ValueError("SCIENTIFIC_MODULE_LOADED_BEFORE_PINNED_BINDING")
    finder = _PinnedKernelFinder({name: rows[filename] for name, filename in modules.items()})
    sys.meta_path.insert(0, finder)
    return finder


def loaded_scientific_sources(finder):
    if type(finder) is not _PinnedKernelFinder:
        raise ValueError("EXACT_PINNED_SCIENTIFIC_FINDER_REQUIRED")
    rows = []
    for name, (path, raw, digest) in sorted(finder.modules.items()):
        module = sys.modules.get(name)
        if module is None:
            continue
        loader = getattr(module, "__loader__", None)
        if (type(loader) is not _PinnedSourceLoader or loader.path != path or loader.raw != raw
                or Path(module.__file__) != path or hashlib.sha256(loader.raw).hexdigest() != digest):
            raise ValueError("LOADED_SCIENTIFIC_SOURCE_BINDING_CHANGED")
        rows.append(dict(module=name, path=str(path), sha256=digest, byte_count=len(raw)))
    return rows


def install_preparation_namespace(kernel, *, startup_path, startup_sha256):
    """Bind the adopted kernel and startup extension without package initializers.

    Empty parent namespaces have no filesystem search path. Each project module
    must therefore come from the explicit pinned map, including the extension.
    This entry is intended for a fresh isolated interpreter.
    """
    extension = "ch5_two_asset_hank.multi_province.outer_provincial_worker_startup"
    if startup_sha256 != "ba5a1f8674788b985a189b26d81a3c95b42471b8b890988bed8f63d1a7a5fbf6":
        raise ValueError("ADOPTED_STARTUP_EXTENSION_REQUIRED")
    path = Path(startup_path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("ABSOLUTE_STARTUP_EXTENSION_REQUIRED")
    for ancestor in (path, *path.parents):
        if ancestor.lstat().st_file_attributes & 1024:
            raise ValueError("STARTUP_EXTENSION_REPARSE_POINT")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != startup_sha256:
        raise ValueError("STARTUP_EXTENSION_READBACK_MISMATCH")
    names = [*kernel["module_paths"], extension]
    parents = {name.rsplit(".", index)[0] for name in names
               for index in range(1, name.count(".") + 1)}
    if any(name in sys.modules for name in (*parents, extension)):
        raise ValueError("FRESH_PREPARATION_NAMESPACE_REQUIRED")
    finder = install_pinned_scientific_sources(kernel)
    finder.modules[extension] = (path, raw, startup_sha256)
    for name in sorted(parents, key=lambda value: (value.count("."), value)):
        module = ModuleType(name)
        module.__package__ = name
        module.__path__ = []
        module.__spec__ = importlib.util.spec_from_loader(name, loader=None, is_package=True)
        sys.modules[name] = module
        if "." in name:
            parent, child = name.rsplit(".", 1)
            setattr(sys.modules[parent], child, module)
    return finder
