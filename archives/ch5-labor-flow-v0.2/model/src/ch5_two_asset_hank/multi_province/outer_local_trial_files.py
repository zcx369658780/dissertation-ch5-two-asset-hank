"""Explicit first-trial copies and before/after audit, never OS write isolation.

Only new copies receive the conventional read-only attribute. Originals, ACLs
and global settings are untouched. Receipts stay in memory for the existing
supervisor-log channel; this module creates no extra runtime output files.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MODE = 'OWNER_ADOPTED_LIGHT_FIRST_LOCAL_TRIAL'


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _safe(path):
    path = Path(path)
    _need(path.is_absolute() and '..' not in path.parts, 'EXACT_TRIAL_PATH_REQUIRED')
    for p in reversed((path, *path.parents)):
        s = p.lstat()
        _need(not stat.S_ISLNK(s.st_mode) and not getattr(s, 'st_file_attributes', 0) & 0x400,
              'TRIAL_REPARSE_PATH_DENIED')
    return path


def _stamp(path):
    s = _safe(path).stat()
    _need(stat.S_ISREG(s.st_mode), 'REGULAR_TRIAL_FILE_REQUIRED')
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _read(path, size, pin):
    before = _stamp(path)
    _need(before[2] == size, 'TRIAL_FILE_SIZE_CHANGED')
    with path.open('rb') as f:
        s = os.fstat(f.fileno())
        _need((s.st_dev, s.st_ino) == before[:2], 'TRIAL_FILE_OPEN_CHANGED')
        raw = f.read(size + 1)
    _need(before == _stamp(path) and len(raw) == size and _sha(raw) == pin,
          'TRIAL_FILE_BYTES_CHANGED')
    return raw, before


def _relative(value):
    _need(type(value) is str and 0 < len(value) <= 1024 and '\\' not in value and ':' not in value
          and '\0' not in value, 'RELATIVE_TRIAL_COPY_NAME_REQUIRED')
    parts = value.split('/')
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
    _need(all(p not in ('', '.', '..') and not p.endswith(('.', ' '))
              and not any(c in p for c in '<>"|?*') and p.split('.')[0].upper() not in reserved for p in parts),
          'RELATIVE_TRIAL_COPY_NAME_REQUIRED')
    return value


class LocalTrialFiles:
    """A single-use audit over the exact copied file set and startup contract."""
    def __init__(self, *args, **kwargs):
        raise ValueError('TRIAL_COPY_FACTORY_REQUIRED')

    def _verify(self):
        _need(_sha(self.manifest_raw) == self._manifest_pin, 'TRIAL_MANIFEST_CHANGED')
        allowed = {copy for _, copy, *_ in self._files} | self._input_dirs
        for folder in self._input_dirs:
            for child in _safe(folder).iterdir():
                _need(child in allowed, 'UNDECLARED_TRIAL_INPUT_ENTRY')
        for p, identity in self._directories:
            s = _safe(p).stat()
            _need((s.st_dev, s.st_ino) == identity and stat.S_ISDIR(s.st_mode), 'TRIAL_DIRECTORY_CHANGED')
        for source, copy, size, pin, original_stamp, copy_stamp in self._files:
            _need(_read(source, size, pin)[1] == original_stamp, 'TRIAL_ORIGINAL_IDENTITY_CHANGED')
            _need(_read(copy, size, pin)[1] == copy_stamp, 'TRIAL_COPY_IDENTITY_CHANGED')
            _need(not copy.stat().st_mode & stat.S_IWUSR, 'TRIAL_COPY_READONLY_ATTRIBUTE_CHANGED')

    def begin(self):
        _need(self._status == 'PREPARED', 'UNUSED_TRIAL_COPIES_REQUIRED')
        self._status = 'ACTIVE'
        try:
            self._verify()
        except BaseException as error:
            self.fail(error)
            raise

    def check_record(self, record_raw):
        _need(self._status == 'ACTIVE' and type(record_raw) is bytes and len(record_raw) <= 16384,
              'ACTIVE_TRIAL_RECORD_REQUIRED')
        record = json.loads(record_raw)
        _need(record['contract_sha256'] == self._contract_pin
              and record['file_protection'] == dict(mode=MODE, manifest_sha256=self._manifest_pin)
              and record['deny_unrouted_and_native_writes'] is False, 'TRIAL_STARTUP_RECORD_CHANGED')
        if self._record is None:
            self._record = record_raw
        _need(self._record == record_raw, 'TRIAL_STARTUP_RECORD_CHANGED')

    def finish(self):
        _need(self._status == 'ACTIVE', 'ACTIVE_TRIAL_COPIES_REQUIRED')
        try:
            self._verify()
            self._status = 'AUDITED_NOT_OS_ISOLATED'
        except BaseException as error:
            self.fail(error)
            raise

    def fail(self, error):
        self._status = 'STOPPED'
        if self._failure is None:
            self._failure = type(error).__name__ + ':' + str(error)

    def snapshot(self):
        return dict(status=self._status, failure=self._failure, mode=MODE,
                    manifest_sha256=self._manifest_pin, contract_sha256=self._contract_pin,
                    files=len(self._files), conventional_readonly_copies=True,
                    native_write_isolation=False, runtime_admitted=False, new_run_budget=0)


def prepare_local_trial_files(run_root, files, *, contract_sha256, worker_output_paths, max_copy_bytes):
    """Copy an explicit finite file list to a new root, retaining partial failures.

    max_copy_bytes limits engineering preparation only; it grants no scientific
    IO budget. No recursion, ACL change, process launch or scientific call.
    """
    _need(type(contract_sha256) is str and re.fullmatch('[0-9a-f]{64}', contract_sha256),
          'TRIAL_CONTRACT_PIN_REQUIRED')
    _need(type(max_copy_bytes) is int and max_copy_bytes > 0 and type(files) is tuple
          and 0 < len(files) <= 128, 'EXPLICIT_FINITE_TRIAL_FILE_SET_REQUIRED')
    _need(type(worker_output_paths) is dict and set(worker_output_paths) == {'origin', 'worker_log'}
          and all(type(p) is str for p in worker_output_paths.values()), 'EXACT_TRIAL_OUTPUT_PATHS_REQUIRED')
    for p in worker_output_paths.values():
        output = Path(p)
        _need(output.is_absolute() and '..' not in output.parts and not output.exists() and not output.is_symlink(),
              'NEW_TRIAL_OUTPUT_PATH_REQUIRED')
        _safe(output.parent)
    root = Path(run_root)
    _need(root.is_absolute() and '..' not in root.parts and not root.exists() and not root.is_symlink(),
          'NEW_TRIAL_DIRECTORY_REQUIRED')
    _safe(root.parent)
    saved, names, total = [], set(), 0
    for row in files:
        _need(type(row) is dict and set(row) == {'source', 'relative_path', 'bytes', 'sha256'},
              'EXACT_TRIAL_COPY_ROW_REQUIRED')
        name = _relative(row['relative_path'])
        folded = name.casefold()
        _need(folded not in names and not any(folded.startswith(n + '/') or n.startswith(folded + '/') for n in names),
              'TRIAL_COPY_PATH_COLLISION')
        names.add(folded)
        size, pin = row['bytes'], row['sha256']
        _need(type(size) is int and size > 0 and type(pin) is str and re.fullmatch('[0-9a-f]{64}', pin),
              'EXPLICIT_TRIAL_FILE_PIN_REQUIRED')
        total += size
        _need(total <= max_copy_bytes, 'TRIAL_COPY_PREPARATION_CAP_EXCEEDED')
        source = _safe(row['source'])
        raw, stamp = _read(source, size, pin)
        saved.append((source, name, size, pin, raw, stamp))
    # All source bytes are checked before creating any destination.
    root.mkdir()
    copies = root / 'inputs'
    copies.mkdir()
    result = object.__new__(LocalTrialFiles)
    result._files = []
    result._directories = []
    result._contract_pin, result._status = contract_sha256, 'PREPARED'
    result._failure = result._record = None
    rows = []
    for source, name, size, pin, raw, stamp in saved:
        dest = copies / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        _safe(dest.parent)
        with dest.open('xb') as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        dest.chmod(stat.S_IRUSR)
        result._files.append((source, dest, size, pin, stamp, _stamp(dest)))
        rows.append(dict(source=str(source), copy=str(dest), bytes=size, sha256=pin))
    directories = {root, copies, *root.parents, *(Path(p).parent for p in worker_output_paths.values())}
    for _, dest, *_ in result._files:
        directories.update(p for p in dest.parents if p == root or root in p.parents)
    for p in sorted(directories, key=str):
        s = _safe(p).stat()
        result._directories.append((p, (s.st_dev, s.st_ino)))
    result._input_dirs = {p for p in directories if p == copies or copies in p.parents}
    result.manifest_raw = _canonical(dict(schema='CH5_LIGHT_TRIAL_FILE_COPIES_V1', mode=MODE,
        contract_sha256=contract_sha256, files=rows, copy_bytes=total, copy_root=str(copies),
        worker_output_paths=worker_output_paths,
        native_write_isolation=False, runtime_admitted=False))
    result._manifest_pin = _sha(result.manifest_raw)
    result._verify()
    return result


def restore_local_trial_files(manifest_raw, *, expected_sha256, expected_contract_sha256, max_copy_bytes):
    """Worker-side read-only reconstruction of the parent's already made copies.

    No destination is created or renewed. The parent retains its earlier audit
    independently; this fresh process checks both originals and copies again.
    """
    _need(type(manifest_raw) is bytes and 0<len(manifest_raw)<=1024*1024
          and _sha(manifest_raw)==expected_sha256,'TRIAL_RESTORE_MANIFEST_PIN_CHANGED')
    def pairs(rows):
        d={}
        for k,v in rows:
            _need(k not in d,'DUPLICATE_TRIAL_MANIFEST_KEY');d[k]=v
        return d
    d=json.loads(manifest_raw,object_pairs_hook=pairs)
    _need(type(d) is dict and set(d)=={'schema','mode','contract_sha256','files','copy_bytes','copy_root',
          'worker_output_paths','native_write_isolation','runtime_admitted'}
          and d['schema']=='CH5_LIGHT_TRIAL_FILE_COPIES_V1' and d['mode']==MODE
          and d['contract_sha256']==expected_contract_sha256 and d['native_write_isolation'] is False
          and d['runtime_admitted'] is False and type(d['files']) is list and 0<len(d['files'])<=128
          and type(max_copy_bytes) is int and max_copy_bytes>0,'EXACT_TRIAL_RESTORE_MANIFEST_REQUIRED')
    copies=_safe(d['copy_root']);_need(copies.name=='inputs','EXACT_TRIAL_COPY_ROOT_REQUIRED')
    result=object.__new__(LocalTrialFiles)
    result._files=[];result._directories=[];names=set();total=0
    directories={copies,copies.parent,*copies.parents}
    for row in d['files']:
        _need(type(row) is dict and set(row)=={'source','copy','bytes','sha256'},'EXACT_TRIAL_COPY_ROW_REQUIRED')
        source,copy=_safe(row['source']),_safe(row['copy'])
        _need(copies in copy.parents,'TRIAL_RESTORE_COPY_OUTSIDE_ROOT')
        name=_relative(copy.relative_to(copies).as_posix()).casefold()
        _need(name not in names,'TRIAL_COPY_PATH_COLLISION');names.add(name)
        size,pin=row['bytes'],row['sha256']
        _need(type(size) is int and size>0 and type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin),
              'EXPLICIT_TRIAL_FILE_PIN_REQUIRED')
        total+=size;_need(total<=max_copy_bytes,'TRIAL_COPY_PREPARATION_CAP_EXCEEDED')
        result._files.append((source,copy,size,pin,_read(source,size,pin)[1],_read(copy,size,pin)[1]))
        directories.update(p for p in copy.parents if p==copies or copies in p.parents)
    _need(type(d['copy_bytes']) is int and d['copy_bytes']==total and type(d['worker_output_paths']) is dict
          and set(d['worker_output_paths'])=={'origin','worker_log'},'TRIAL_RESTORE_TOTAL_OR_OUTPUTS_CHANGED')
    for p in d['worker_output_paths'].values():directories.add(_safe(Path(p).parent))
    for p in sorted(directories,key=str):
        s=_safe(p).stat();result._directories.append((p,(s.st_dev,s.st_ino)))
    result._input_dirs={p for p in directories if p==copies or copies in p.parents}
    result.manifest_raw=manifest_raw;result._manifest_pin=expected_sha256;result._contract_pin=expected_contract_sha256
    result._status='PREPARED';result._failure=result._record=None
    result._verify();return result
