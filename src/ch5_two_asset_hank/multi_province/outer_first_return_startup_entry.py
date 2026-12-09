"""Pinned worker startup composition, with public scientific dispatch closed.

This capsule support has only standard-library imports. Original modules are
compiled from the exact checked bundle, not imported via package initializers.
Private dispatch accepts an explicit opaque backend and evidence port for
offline checks only. Adopted light-copy auditing is separate from full OS
confinement. No production trust/Win32/write-confinement port exists.
"""


def main(argv=None):
    raise ValueError('FIRST_RETURN_STARTUP_RUNTIME_NOT_ADMITTED')


if __name__ == '__main__':
    main()

import base64
from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from types import ModuleType

SCHEMA = 'CH5_FIRST_RETURN_SAVED_STARTUP_PACKET_V1'
COMPONENTS = ('startup', 'transport', 'frozen_manifest', 'frozen_files', 'policy', 'output_target')
MP = 'src/ch5_two_asset_hank/multi_province/'
BOOTSTRAP_MODULES = ('outer_runtime_guards', 'outer_source_module_binding', 'outer_source_bundle')
PORT_METHODS = ('check_parent', 'check_process', 'check_environment', 'check_write_confinement')


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _json(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            _require(key not in result, 'DUPLICATE_STARTUP_KEY')
            result[key] = value
        return result
    def constant(value):
        raise ValueError('NONFINITE_STARTUP_JSON')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def _digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _decode(text, limit=2 * 1024 * 1024):
    _require(type(text) is str and 0 < len(text) <= 4 * ((limit + 2) // 3), 'BOUNDED_STARTUP_BASE64_REQUIRED')
    raw = base64.b64decode(text, validate=True)
    _require(0 < len(raw) <= limit, 'BOUNDED_STARTUP_COMPONENT_REQUIRED')
    return raw


def inspect_startup_packet(raw, *, expected_sha256):
    """Validate external bytes first; no file, import, reservation or backend IO."""
    _require(type(raw) is bytes and 0 < len(raw) <= 4 * 1024 * 1024
             and _digest(expected_sha256) and _sha(raw) == expected_sha256, 'STARTUP_PACKET_PIN_CHANGED')
    value = _json(raw)
    _require(type(value) is dict and set(value) == {'schema', 'source_root', 'module_paths', 'components', 'import_event_limit'}
             and value['schema'] == SCHEMA, 'EXACT_SAVED_STARTUP_PACKET_REQUIRED')
    root = value['source_root']
    _require(type(root) is str and '\0' not in root and Path(root).is_absolute() and '..' not in Path(root).parts,
             'EXACT_STARTUP_SOURCE_ROOT_REQUIRED')
    paths = value['module_paths']
    _require(type(paths) is dict and paths and len(paths) <= 128
             and all(type(k) is str and re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*', k)
                     and type(p) is str and '\\' not in p and ':' not in p and '\0' not in p
                     and not Path(p).is_absolute() and '..' not in Path(p).parts and p.endswith('.py')
                     for k, p in paths.items()) and len(set(paths.values())) == len(paths), 'EXACT_STARTUP_MODULE_PATHS_REQUIRED')
    _require(type(value['import_event_limit']) is int and 0 < value['import_event_limit'] <= 8192,
             'BOUNDED_STARTUP_IMPORT_EVENT_LIMIT_REQUIRED')
    rows = value['components']
    _require(type(rows) is dict and set(rows) == set(COMPONENTS), 'EXACT_STARTUP_COMPONENT_SET_REQUIRED')
    decoded = {}
    for name, row in rows.items():
        _require(type(row) is dict and set(row) == {'data_b64', 'sha256'} and _digest(row['sha256']),
                 'EXACT_STARTUP_COMPONENT_PIN_REQUIRED')
        component = _decode(row['data_b64'])
        _require(_sha(component) == row['sha256'], 'STARTUP_COMPONENT_PIN_CHANGED')
        decoded[name] = component
    return value, decoded


def _safe(path):
    path = Path(path)
    _require(path.is_absolute() and '..' not in path.parts, 'ABSOLUTE_STARTUP_PATH_REQUIRED')
    for ancestor in reversed((path, *path.parents)):
        info = ancestor.lstat()
        attributes = getattr(info, 'st_file_attributes', None)
        _require(os.name != 'nt' or attributes is not None, 'STARTUP_REPARSE_STATE_UNKNOWN')
        _require(not stat.S_ISLNK(info.st_mode) and not (attributes or 0) & 1024, 'STARTUP_REPARSE_PATH_DENIED')
    return path


def _load_source_bundle(value, components, *, namespace, external_modules):
    """Load three pinned metadata compilers, then all original source bodies."""
    root = _safe(value['source_root'])
    wire = _json(components['transport'])
    source = _json(_decode(wire['source_plan_b64']))
    rows = source['files']
    declaration = _canonical(dict(kind='DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED', files=rows))
    _require({r['path'] for r in rows} == set(value['module_paths'].values())
             and len(rows) == len(value['module_paths']), 'STARTUP_COMPLETE_SOURCE_SET_CHANGED')
    _require(type(namespace) is str and re.fullmatch(r'_ch5_verified_[A-Za-z0-9_]+', namespace)
             and not any(n == namespace or n.startswith(namespace + '.') for n in sys.modules), 'UNUSED_STARTUP_NAMESPACE_REQUIRED')
    # No caller-supplied file is compiled until EVERY source pin is read back.
    originals = {}
    for row in rows:
        path = _safe(root / row['path'])
        before = path.stat()
        _require(stat.S_ISREG(before.st_mode) and type(row['byte_count']) is int
                 and 0 < row['byte_count'] == before.st_size <= 2 * 1024 * 1024, 'BOUNDED_STARTUP_SOURCE_REQUIRED')
        with path.open('rb') as stream:
            opened = os.fstat(stream.fileno())
            _require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), 'STARTUP_SOURCE_OPEN_CHANGED')
            raw = stream.read(2 * 1024 * 1024 + 1)
        after = _safe(path).stat()
        key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        _require(key(before) == key(after) and len(raw) == row['byte_count']
                 and _sha(raw) == row['sha256'], 'STARTUP_ORIGINAL_SOURCE_CHANGED')
        originals[row['path']] = raw
    compiler_ns = namespace + '_compiler'
    _require(not any(n == compiler_ns or n.startswith(compiler_ns + '.') for n in sys.modules),
             'UNUSED_STARTUP_COMPILER_NAMESPACE_REQUIRED')
    package = ModuleType(compiler_ns)
    package.__path__ = []
    sys.modules[compiler_ns] = package
    modules = {}
    for name in BOOTSTRAP_MODULES:
        path = MP + name + '.py'
        module = ModuleType(compiler_ns + '.' + name)
        module.__file__ = str(root / path)
        module.__package__ = compiler_ns
        sys.modules[module.__name__] = module
        setattr(package, name, module)
        exec(compile(originals[path], module.__file__, 'exec', dont_inherit=True, optimize=0), vars(module))
        modules[name] = module
    verified = modules['outer_runtime_guards'].VerifiedSourceBytes.capture(root, declaration, _sha(declaration))
    loader = modules['outer_source_bundle']
    plan = loader.prepare_source_bundle(verified, value['module_paths'], namespace, external_modules=external_modules,
                                        expected_manifest_sha256=_sha(declaration), import_event_limit=value['import_event_limit'])
    return loader._execute_prepared_bundle(plan)


def _restore_frozen_data(components, bound, by_path):
    """Restore saved NPY/JSON bytes with original constructors; no new grid."""
    manifest = _json(components['frozen_manifest'])
    files = _json(components['frozen_files'])
    arrays = manifest['arrays']
    _require(type(arrays) is list and len(arrays) == 4
             and [r['role'] for r in arrays] == ['b', 'a', 'z', 'switch_matrix'], 'EXACT_FROZEN_GRID_ROLES_REQUIRED')
    rows = [*arrays, manifest['parameters'], manifest['controls']]
    _require(type(files) is dict and set(files) == {r['filename'] for r in rows} and len(files) == 6,
             'EXACT_FROZEN_FILE_SET_REQUIRED')
    saved = {}
    for row in rows:
        raw = _decode(files[row['filename']], limit=1024 * 1024)
        _require(type(row['bytes']) is int and len(raw) == row['bytes'] and _sha(raw) == row['sha256'],
                 'FROZEN_ORIGINAL_BYTES_CHANGED')
        saved[row['filename']] = raw
    np = bound.plan.external_modules['numpy']
    vectors = [np.load(io.BytesIO(saved[row['filename']]), allow_pickle=False) for row in arrays]
    for row, array in zip(arrays, vectors):
        actual = dict(dtype=array.dtype.str, shape=list(array.shape), sha256=_sha(array.tobytes(order='A')))
        _require(actual == row['array_identity'] and array.dtype.kind == 'f' and bool(np.isfinite(array).all()),
                 'FROZEN_GRID_ARRAY_IDENTITY_CHANGED')
    anchor = bound.modules[by_path['exports/matlab_faithful_two_asset_ha.py']]
    contracts = bound.modules[by_path['src/ch5_two_asset_hank/contracts.py']]
    configs = {}
    for name in ('parameters', 'controls'):
        row = manifest[name]
        doc = _json(saved[row['filename']])
        _require(_sha(_canonical(doc['values'])) == row['canonical_sha256'] == doc['canonical_sha256'],
                 'FROZEN_PARAMETER_OR_CONTROL_VALUES_CHANGED')
        configs[name] = doc['values']
    grid = anchor.MatlabFaithfulHJBGrid(*vectors)
    identity = {row['role']: row['array_identity'] for row in arrays}
    _require(_sha(_canonical(identity)) == manifest['actual_grid_sha256'], 'FROZEN_GRID_MANIFEST_IDENTITY_CHANGED')
    return grid, contracts.EconomicParams(**configs['parameters']), anchor.MatlabFaithfulHJBNumerics(**configs['controls'])


@dataclass(frozen=True, init=False)
class PreparedStartupEntry:
    bundle: object
    session: object
    packet_raw: bytes
    _state: dict = field(repr=False)

    def __init__(self, *args, **kwargs):
        raise ValueError('STARTUP_ENTRY_FACTORY_REQUIRED')

    def check(self):
        state = self._state
        _require(all(a is b for a, b in zip((self.bundle, self.session, self.packet_raw), state['refs'])),
                 'STARTUP_ENTRY_OBJECT_CHANGED')
        self.session.check()
        _require(self.session.contract.contract_json == state['contract_raw'], 'STARTUP_ENTRY_CONTRACT_CHANGED')

    def _check_returned(self, result):
        # The original contract deliberately requires an OPEN counter. Never
        # reopen or weaken it merely to perform final protection readback.
        state = self._state
        _require(all(a is b for a, b in zip((self.bundle, self.session, self.packet_raw), state['refs']))
                 and all(a is b for a, b in zip((self.session.worker_entry, self.session.contract, self.session.output_budget),
                                                 state['session_refs']))
                 and self.session.contract.contract_json == state['contract_raw'], 'STARTUP_ENTRY_OBJECT_CHANGED')
        _require(result.counter_snapshot.status == self.session.contract.counter._status == 'SEALED'
                 and self.session.snapshot()['status'] == 'ROOT_OUTPUT_RETURNED_NOT_RUNTIME_ACCEPTED',
                 'STARTUP_TERMINAL_ROOT_RETURN_REQUIRED')
        self.bundle.check()
        self.session.worker_entry.check()
        self.session.output_budget.check()

    def snapshot(self):
        state = self._state
        return dict(schema='CH5_PREPARED_SAVED_STARTUP_ENTRY_V1', status=self._state['status'], failure=self._state['failure'],
                    file_audit_failure=state.get('file_audit_failure'),
                    startup_packet_sha256=_sha(self.packet_raw), full_original_modules_loaded=len(self.bundle.modules),
                    session=self.session.snapshot(), actual_environment_qualified=False, parent_authenticated=False,
                    file_protection=None if state.get('local_files') is None else state['local_files'].snapshot(),
                    actual_process_protection_verified=False, unrouted_native_writes_covered=False,
                    cross_process_worker_verified=False, runtime_admitted=False, scientific_acceptance=False,
                    Results=False, REAL_GE=False, new_run_budget=0)


def _prepare_startup_entry(raw, *, expected_sha256, contract_raw, expected_contract_sha256,
                           worker_declaration_raw, capsule_raw, allocation_raw, external_modules, namespace):
    """Private complete local assembly. No decision, input consumption or solver."""
    value, components = inspect_startup_packet(raw, expected_sha256=expected_sha256)
    _require(type(contract_raw) is bytes and 0 < len(contract_raw) <= 16384
             and _digest(expected_contract_sha256) and _sha(contract_raw) == expected_contract_sha256,
             'STARTUP_EXTERNAL_CONTRACT_PIN_CHANGED')
    contract = _json(contract_raw)
    for component, key in ((worker_declaration_raw, 'worker_declaration_sha256'), (capsule_raw, 'capsule_sha256'),
                           (allocation_raw, 'output_allocation_sha256'), (components['policy'], 'policy_sha256'),
                           (components['output_target'], 'output_target_sha256')):
        _require(type(component) is bytes and _sha(component) == contract[key], 'STARTUP_CONTRACT_COMPONENT_CHANGED')
    bound = _load_source_bundle(value, components, namespace=namespace, external_modules=external_modules)
    by_path = {path: name for name, path in value['module_paths'].items()}
    entries = bound.modules[by_path[MP + 'outer_dormant_worker_entry.py']]
    session_module = bound.modules[by_path[MP + 'outer_first_return_worker_session.py']]
    source = _json(_decode(_json(components['transport'])['source_plan_b64']))
    roles = {role: bound.modules[by_path[path]] for role, path in source['source_roles'].items()}
    grid, params, numerics = _restore_frozen_data(components, bound, by_path)
    prepared = entries.prepare_worker_entry(components['startup'], components['transport'],
                                            expected_startup_sha256=_sha(components['startup']),
                                            expected_transport_sha256=_sha(components['transport']))
    hydrated = entries._rehydrate_worker_entry(prepared, np=bound.plan.external_modules['numpy'], adapter=roles['adapter'],
                                               grid=grid, params=params, numerics=numerics, modules=roles,
                                               source_root=Path(value['source_root']))
    capsule = session_module.attempts._json(capsule_raw)
    _require(capsule['execution_sha256'] == hydrated.inputs.plan.execution_sha256, 'STARTUP_CAPSULE_RECORD_CHANGED')
    session = session_module.prepare_first_return_worker_session(hydrated, contract_raw=contract_raw,
        expected_contract_sha256=expected_contract_sha256, policy_raw=components['policy'],
        worker_declaration_raw=worker_declaration_raw, capsule_raw=capsule_raw, allocation_raw=allocation_raw,
        output_target_identity_raw=components['output_target'])
    bound.bind_first_return_worker_session(session)
    return _prepared_startup_entry(bound, session, session_module, raw)


def _prepared_startup_entry(bound, session, session_module, raw):
    """Private terminal-state holder, shared by the assembly and offline tests."""
    session.check()
    _require(type(session) is session_module.FirstReturnWorkerSession and session.snapshot()['status'] == 'PREPARED',
             'STARTUP_ORIGINAL_PREPARED_SESSION_REQUIRED')
    result = object.__new__(PreparedStartupEntry)
    state = dict(refs=(bound, session, raw), status='PREPARED', failure=None, session_module=session_module,
                 contract_raw=session.contract.contract_json,
                 session_refs=(session.worker_entry, session.contract, session.output_budget))
    for key, value in dict(bundle=bound, session=session, packet_raw=raw, _state=state).items():
        object.__setattr__(result, key, value)
    result.check()
    return result


def _method_key(method):
    function = getattr(method, '__func__', method)
    return (getattr(method, '__self__', None), function, getattr(function, '__code__', None))


def _light_source_copies(value, components, manifest, *, original_root=None):
    source = _json(_decode(_json(components['transport'])['source_plan_b64']))
    rows = source['files']
    root = Path(manifest['copy_root'])
    copies = {Path(row['copy']): row for row in manifest['files']}
    _require(root.is_absolute() and {r['path'] for r in rows} == set(value['module_paths'].values()),
             'LIGHT_TRIAL_COMPLETE_SOURCE_SET_REQUIRED')
    for row in rows:
        copy = copies.get(root / row['path'])
        _require(copy is not None and copy['bytes'] == row['byte_count'] and copy['sha256'] == row['sha256']
                 and (original_root is None or Path(copy['source']) == original_root / row['path']),
                 'LIGHT_TRIAL_SOURCE_COPY_CHANGED')
    return root


def prepare_light_startup_packet(raw, *, expected_sha256, local_files):
    """Prepare new startup metadata pointing to exact copies; preserve components.

    This does not modify the original packet, source plan or saved A inputs,
    load any module, consume input, reserve an attempt or launch a worker.
    """
    value, components = inspect_startup_packet(raw, expected_sha256=expected_sha256)
    manifest = _json(local_files.manifest_raw)
    root = _light_source_copies(value, components, manifest, original_root=Path(value['source_root']))
    value['source_root'] = str(root)
    return _canonical(value)


def _dispatch_startup_entry(prepared, handoff, *, expected_context_sha256, evidence_port, sample_provider, backend,
                            local_files=None):
    """Offline private composition: explicit opaque backend, never a default HA.

    The injected port must reject stale/foreign parent, process, environment and
    write evidence against this exact immutable record at EVERY phase. For the
    adopted light trial, explicit local_files replace full write confinement:
    hash originals/copies once before and after; phase checks bind the record
    without rescanning all files. Parent/process/environment checks stay.
    Port callbacks are a test seam, not an installed authenticating authority.
    Public entry remains closed and this function grants no qualification.
    """
    _require(type(prepared) is PreparedStartupEntry and prepared._state['status'] == 'PREPARED',
             'UNUSED_STARTUP_ENTRY_REQUIRED')
    state = prepared._state
    state['status'] = 'HANDOFF_ATTEMPTED'
    local_started = False
    try:
        prepared.check()
        _require(backend is not None and callable(sample_provider), 'EXPLICIT_OFFLINE_BACKEND_AND_SAMPLES_REQUIRED')
        port_names = PORT_METHODS if local_files is None else PORT_METHODS[:-1]
        methods = {name: getattr(evidence_port, name, None) for name in port_names}
        _require(all(callable(method) for method in methods.values()), 'COMPLETE_STARTUP_EVIDENCE_PORT_REQUIRED')
        keys = {name: _method_key(method) for name, method in methods.items()}
        sample_key = _method_key(sample_provider)
        contract = _json(prepared.session.contract.contract_json)
        _require(type(handoff) is dict and type(handoff.get('parent_context_raw')) is bytes
                 and _digest(expected_context_sha256)
                 and _sha(handoff['parent_context_raw']) == expected_context_sha256,
                 'STARTUP_HANDOFF_CONTEXT_PIN_CHANGED')
        context = _json(handoff['parent_context_raw'])
        allocation = _json(handoff['allocation_raw'])
        # A fixed broker policy describes required protection, never its success.
        write_paths = {role: row['path'] for role, row in allocation['roles'].items() if row['owner'] == 'worker'}
        _require(set(write_paths) == {'origin', 'worker_log'}, 'STARTUP_WORKER_WRITE_ROLE_SET_CHANGED')
        record = dict(schema='CH5_STARTUP_EXACT_EVIDENCE_RECORD_V1',
            startup_packet_sha256=_sha(prepared.packet_raw), contract_sha256=_sha(prepared.session.contract.contract_json),
            context_sha256=expected_context_sha256, decision_sha256=context['decision_sha256'],
            scope_sha256=contract['scope_sha256'], original_packet_sha256=contract['original_packet_sha256'],
            counter_identity=contract['counter_identity'], capsule_sha256=contract['capsule_sha256'],
            worker_declaration_sha256=contract['worker_declaration_sha256'],
            output_allocation_sha256=contract['output_allocation_sha256'],
            fixed_attempt_sha256=context['fixed_attempt_sha256'], capsule_attempt_sha256=context['capsule_attempt_sha256'],
            observed_pid=os.getpid(), observed_parent_pid=os.getppid(), worker_output_roles=write_paths,
            deny_unrouted_and_native_writes=local_files is None, deny_unapproved_descendants=True)
        file_methods = {}
        if local_files is not None:
            manifest_raw = local_files.manifest_raw
            manifest = _json(manifest_raw)
            _require(manifest['schema'] == 'CH5_LIGHT_TRIAL_FILE_COPIES_V1'
                     and manifest['mode'] == 'OWNER_ADOPTED_LIGHT_FIRST_LOCAL_TRIAL'
                     and manifest['contract_sha256'] == record['contract_sha256']
                     and manifest['worker_output_paths'] == write_paths
                     and manifest['native_write_isolation'] is False and manifest['runtime_admitted'] is False,
                     'LIGHT_TRIAL_MANIFEST_RECORD_CHANGED')
            startup_value, startup_components = inspect_startup_packet(prepared.packet_raw,
                expected_sha256=_sha(prepared.packet_raw))
            copy_root = _light_source_copies(startup_value, startup_components, manifest)
            _require(Path(startup_value['source_root']) == prepared.bundle.plan.verified.root == copy_root
                     and set(prepared.bundle.plan.module_paths.values()) == set(startup_value['module_paths'].values()),
                     'LIGHT_TRIAL_MUST_LOAD_COPIED_SOURCES')
            file_methods = {name: getattr(local_files, name, None) for name in
                            ('begin', 'check_record', 'finish', 'fail', 'snapshot')}
            _require(all(callable(method) for method in file_methods.values()), 'COMPLETE_LIGHT_TRIAL_FILES_REQUIRED')
            file_keys = {name: _method_key(method) for name, method in file_methods.items()}
            record['file_protection'] = dict(mode=manifest['mode'], manifest_sha256=_sha(manifest_raw))
            state['local_files'] = local_files
            local_started = True
            _require(file_methods['begin']() is None, 'LIGHT_TRIAL_BEGIN_MUST_CHECK_OR_RAISE')
        record_raw = _canonical(record)
        state['evidence_record_raw'] = record_raw

        def check_evidence(returned=None):
            def check():
                if returned is None:
                    prepared.check()
                else:
                    prepared._check_returned(returned)
            check()
            _require(all(all(a is b for a, b in zip(_method_key(getattr(evidence_port, name, None)), keys[name]))
                         for name in port_names), 'STARTUP_EVIDENCE_PORT_CHANGED')
            for name, method in methods.items():
                _require(method(record_raw) is None, 'STARTUP_EVIDENCE_PORT_MUST_CHECK_OR_RAISE:' + name)
                _require(all(all(a is b for a, b in zip(_method_key(getattr(evidence_port, key, None)), keys[key]))
                             for key in port_names), 'STARTUP_EVIDENCE_PORT_CHANGED')
            if local_files is not None:
                _require(local_files.manifest_raw == manifest_raw and all(
                    all(a is b for a, b in zip(_method_key(getattr(local_files, key, None)), file_keys[key]))
                    for key in file_methods), 'LIGHT_TRIAL_FILES_CHANGED')
                _require(file_methods['check_record'](record_raw) is None, 'LIGHT_TRIAL_RECORD_MUST_CHECK_OR_RAISE')
                _require(local_files.manifest_raw == manifest_raw and all(
                    all(a is b for a, b in zip(_method_key(getattr(local_files, key, None)), file_keys[key]))
                    for key in file_methods), 'LIGHT_TRIAL_FILES_CHANGED')
            check()
            _require(all(a is b for a, b in zip(_method_key(sample_provider), sample_key)),
                     'STARTUP_SAMPLE_PROVIDER_CHANGED')

        def sample():
            check_evidence()
            return sample_provider()

        check_evidence()  # Before any input consumption, worker attempt or output.
        module = state['session_module']
        module._adopt_first_return_worker_session(prepared.session, handoff,
            expected_context_sha256=expected_context_sha256, sample_provider=sample)
        result = module._execute_first_return_worker_session(prepared.session, _backend=backend)
        check_evidence(result)  # Failed final evidence retains output but cannot accept it.
        if local_files is not None:
            _require(file_methods['finish']() is None, 'LIGHT_TRIAL_FINISH_MUST_CHECK_OR_RAISE')
        state['status'] = 'OFFLINE_ROOT_RETURNED_NOT_RUNTIME_ACCEPTED'
        return result
    except BaseException as error:
        state.update(status='STOPPED', failure=type(error).__name__ + ':' + str(error))
        if local_started:
            # Retain the primary failure, and audit after failed opaque work too.
            try:
                if file_methods['snapshot']()['status'] == 'ACTIVE':
                    file_methods['finish']()
            except BaseException as audit_error:
                state['file_audit_failure'] = type(audit_error).__name__ + ':' + str(audit_error)
            try:
                file_methods['fail'](error)
            except BaseException as retention_error:
                state['file_audit_failure'] = type(retention_error).__name__ + ':' + str(retention_error)
        raise
