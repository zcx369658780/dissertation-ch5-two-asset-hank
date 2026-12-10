"""External boundary snapshots, never a loader or runtime permission.

Checks detect persistent changes at phase boundaries. They provide no OS write
protection, continuous monitoring, or proof of loaded/executed module provenance.
No project or numerical dependency is imported by this module.
"""
from dataclasses import dataclass, fields, is_dataclass
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import struct
from types import MappingProxyType


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _meter_scope(meter):
    if meter is None:return nullcontext()
    _require(all(callable(getattr(meter,k,None)) for k in ('guard','read_file','sha256','copy_buffer')),
        'EXPLICIT_GUARD_BYTE_METER_PORT_REQUIRED')
    return meter.guard()


def _meter_sha(raw,meter,label):
    return _sha(raw) if meter is None else meter.sha256(raw,label=label)


def _guard_array_sha(array,meter):
    raw=array.tobytes(order='A') if meter is None else meter.copy_buffer(array,order='A',label='guard_array_bytes')
    return _meter_sha(raw,meter,'guard_array_digest')


def _value(value, active=None):
    """Exact data token; reject unknown values rather than silently coerce."""
    kind = type(value)
    if value is None or kind in (bool, int, str, bytes):
        return kind, value
    if kind is float:
        return kind, struct.pack('!d', value)
    active = set() if active is None else active
    _require(id(value) not in active, 'GUARD_CYCLIC_VALUE')
    active.add(id(value))
    try:
        if is_dataclass(value) and not isinstance(value, type):
            return kind, tuple((f.name, _value(getattr(value, f.name), active)) for f in fields(value))
        if kind in (tuple, list):
            return kind, tuple(_value(v, active) for v in value)
        if kind is dict or kind is MappingProxyType:
            return kind, frozenset((_value(k, active), _value(v, active)) for k, v in value.items())
        # Preserve NumPy scalar bytes without importing NumPy or converting values.
        view = memoryview(value)
        _require(view.ndim == 0 and view.format != 'O', 'GUARD_UNSUPPORTED_VALUE')
        return kind, view.format, view.itemsize, view.tobytes()
    except (TypeError, BufferError) as error:
        raise ValueError('GUARD_UNSUPPORTED_VALUE') from error
    finally:
        active.remove(id(value))


def _array_layout(array):
    _require(not array.dtype.hasobject, 'GUARD_OBJECT_ARRAY_FORBIDDEN')
    return (type(array), tuple(array.shape), array.dtype.str, tuple(array.strides),
        tuple(bool(getattr(array.flags, f)) for f in
              ('writeable', 'c_contiguous', 'f_contiguous', 'aligned', 'owndata')),
        array.__array_interface__['data'][0])


@dataclass(frozen=True)
class _ArrayGuard:
    array: object
    base: object
    layout: tuple
    sha256: str
    byte_meter: object=None
    _meter_reference: object=None

    @classmethod
    def capture(cls, array,*,byte_meter=None):
        layout=_array_layout(array)
        with _meter_scope(byte_meter):
            return cls(array,array.base,layout,_guard_array_sha(array,byte_meter),byte_meter,byte_meter)

    def check_layout(self, array):
        _require(self.byte_meter is self._meter_reference,'GUARD_BYTE_METER_OBJECT_CHANGED')
        # Metadata must be checked before a potentially changed strided read.
        _require(array is self.array and array.base is self.base
                 and _array_layout(array) == self.layout, 'GUARD_ARRAY_OBJECT_OR_LAYOUT_CHANGED')

    def check(self, array):
        self.check_layout(array)
        with _meter_scope(self.byte_meter):
            _require(_guard_array_sha(array,self.byte_meter) == self.sha256, 'GUARD_ARRAY_BYTES_CHANGED')


def _objects(roots):
    request, grid, modules = roots['request'], roots['grid'], roots['modules']
    _require(type(modules) is dict and all(type(k) is str for k in modules), 'GUARD_MODULE_MAPPING_REQUIRED')
    objects = dict(roots)
    objects.update(inputs=request.inputs, context=request.context, wage_record=request.inputs.wage_record)
    objects.update((f'grid.{key}', getattr(grid, key)) for key in ('b', 'a', 'z', 'switch_matrix'))
    objects.update((f'inputs.{key}', getattr(request.inputs, key)) for key in ('wages', 'labor_weights'))
    objects.update((f'module.{key}', value) for key, value in modules.items())
    return objects


def _values(roots):
    request, inputs = roots['request'], roots['request'].inputs
    return _value((
        tuple(getattr(request, key) for key in ('origin_index', 'transfer_income', 'borrowing_rate_gap')),
        tuple(getattr(inputs, key) for key in
              ('r_a', 'r_b', 'origin_index', 'expected_context_id', 'expected_province_order')),
        request.context, inputs.wage_record, roots['params'], roots['numerics'], roots['binding']))


@dataclass(frozen=True)
class ExternalStateGuard:
    """Strong object references plus exact value/layout/content snapshots."""
    objects: object
    arrays: object
    values: tuple
    byte_meter: object=None
    _meter_reference: object=None

    @classmethod
    def capture(cls, *, request, grid, params, numerics, modules, np, binding,byte_meter=None):
        roots = dict(request=request, grid=grid, params=params, numerics=numerics,
                     modules=modules, np=np, binding=binding)
        objects = _objects(roots)
        arrays = {key: _ArrayGuard.capture(value,byte_meter=byte_meter) for key, value in objects.items()
                  if key.startswith(('grid.', 'inputs.'))}
        return cls(MappingProxyType(objects), MappingProxyType(arrays), _values(roots),byte_meter,byte_meter)

    def check(self, *, request, grid, params, numerics, modules, np, binding):
        _require(self.byte_meter is self._meter_reference,'GUARD_BYTE_METER_OBJECT_CHANGED')
        roots = dict(request=request, grid=grid, params=params, numerics=numerics,
                     modules=modules, np=np, binding=binding)
        _require(all(roots[key] is self.objects[key] for key in roots), 'GUARD_ROOT_OBJECT_CHANGED')
        objects = _objects(roots)
        _require(objects.keys() == self.objects.keys()
                 and all(value is self.objects[key] for key, value in objects.items()),
                 'GUARD_EXTERNAL_OBJECT_CHANGED')
        for key, guard in self.arrays.items():
            _require(guard.byte_meter is self.byte_meter,'GUARD_ARRAY_METER_CHANGED')
            guard.check_layout(objects[key])
        for key, guard in self.arrays.items():
            guard.check(objects[key])
        _require(_values(roots) == self.values, 'GUARD_EXTERNAL_VALUE_CHANGED')


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'SOURCE_DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def _source_relative(name):
    _require(type(name) is str and '\\' not in name and ':' not in name, 'SOURCE_PATH_INVALID')
    path = PurePosixPath(name)
    _require(not path.is_absolute() and str(path) == name and '..' not in path.parts
             and path.suffix == '.py'
             and (path.parts[:2] == ('src', 'ch5_two_asset_hank') or path.parts[:1] == ('exports',)),
             'SOURCE_PATH_OUTSIDE_FIXED_ROOTS')
    _require(all(part and part[-1] not in '. ' for part in path.parts), 'SOURCE_PATH_ALIAS_FORBIDDEN')
    return path


def _regular_path(path):
    """Inspect every ancestor; never resolve through a link/junction first."""
    for candidate in reversed((path, *path.parents)):
        info = os.lstat(candidate)
        attributes = getattr(info, 'st_file_attributes', None)
        _require(os.name != 'nt' or attributes is not None, 'SOURCE_REPARSE_STATE_UNKNOWN')
        _require(not stat.S_ISLNK(info.st_mode) and not (attributes or 0) & 1024, 'SOURCE_REPARSE_STOP')
        _require(stat.S_ISREG(info.st_mode) if candidate == path else stat.S_ISDIR(info.st_mode),
                 'SOURCE_REGULAR_FILE_AND_DIRECTORIES_REQUIRED')
    return info


def _read_source(root, relative,byte_meter=None,limit=None):
    path = root.joinpath(*_source_relative(relative).parts)
    if byte_meter is not None:return byte_meter.read_file(path,limit,label=path.name)
    before = _regular_path(path)
    raw = path.read_bytes()
    after = _regular_path(path)
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    _require(identity(before) == identity(after), 'SOURCE_CHANGED_DURING_READ')
    return raw


@dataclass(frozen=True)
class VerifiedSourceBytes:
    """Read-only bytes from a pinned declaration; no compile/exec/import.

    A later loader must bind these bytes to its actual module objects. File
    inspection alone does not establish that provenance or grant execution.
    """
    root: Path
    declaration: bytes
    declaration_sha256: str
    files: object
    byte_meter: object=None
    _meter_reference: object=None

    @classmethod
    def capture(cls, source_root, consumer_manifest, expected_consumer_manifest_sha256,*,byte_meter=None):
        with _meter_scope(byte_meter):
            return cls._capture(source_root,consumer_manifest,expected_consumer_manifest_sha256,byte_meter)

    @classmethod
    def _capture(cls, source_root, consumer_manifest, expected_consumer_manifest_sha256,byte_meter):
        root = Path(source_root)
        _require(root.is_absolute() and '..' not in root.parts
                 and str(root) == os.path.abspath(root), 'SOURCE_EXPLICIT_ABSOLUTE_ROOT_REQUIRED')
        _require(type(consumer_manifest) is bytes and type(expected_consumer_manifest_sha256) is str
                 and _meter_sha(consumer_manifest,byte_meter,'source_declaration') == expected_consumer_manifest_sha256,
                 'SOURCE_DECLARATION_DIGEST_MISMATCH')
        manifest = json.loads(consumer_manifest, object_pairs_hook=_no_duplicate_keys)
        _require(type(manifest) is dict
                 and manifest.get('kind') == 'DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED'
                 and type(manifest.get('files')) is list and len(manifest['files']) > 0,
                 'SOURCE_FIXED_DECLARATION_REQUIRED')
        files, aliases = {}, set()
        for entry in manifest['files']:
            _require(type(entry) is dict, 'SOURCE_FILE_ENTRY_REQUIRED')
            relative = entry.get('path')
            _source_relative(relative)
            alias = relative.casefold()
            _require(alias not in aliases, 'SOURCE_DUPLICATE_PATH')
            aliases.add(alias)
            _require(type(entry.get('byte_count')) is int and entry['byte_count'] >= 0
                     and type(entry.get('sha256')) is str and len(entry['sha256']) == 64
                     and all(c in '0123456789abcdef' for c in entry['sha256']), 'SOURCE_PIN_INVALID')
            raw = _read_source(root, relative,byte_meter,entry['byte_count'])
            _require(len(raw) == entry['byte_count'] and _meter_sha(raw,byte_meter,'source_file_digest') == entry['sha256'], 'SOURCE_BYTES_MISMATCH')
            files[relative] = raw
        return cls(root, consumer_manifest, expected_consumer_manifest_sha256, MappingProxyType(files),byte_meter,byte_meter)

    def check(self):
        _require(self.byte_meter is self._meter_reference,'SOURCE_BYTE_METER_OBJECT_CHANGED')
        with _meter_scope(self.byte_meter):
            for relative, raw in self.files.items():
                _require(_read_source(self.root, relative,self.byte_meter,len(raw)) == raw, 'SOURCE_BYTES_CHANGED')
