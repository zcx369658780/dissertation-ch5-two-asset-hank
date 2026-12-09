"""Read-only native identity and preentry evidence for a fixed no-model probe."""
import ctypes
import hashlib
from importlib import metadata
import os
from pathlib import Path
import sys
import sysconfig

import ch5_provincial_launch_handshake as launch
from ch5_two_asset_hank.multi_province import outer_process_telemetry as telemetry
from ch5_two_asset_hank.multi_province.outer_runtime_guards import _regular_path

SCOPE = "PROVINCIAL_NO_MODEL_PREENTRY_ENGINEERING"
HANDSHAKE_SHA256 = "dd5f29a8110a0a2c9aaad0c2ad9b3b69b09d02a7e6cb155ec4bc20cb0a55227f"
FALSE_FLAGS = ("runtime_admitted", "producer_authenticated", "trusted_delivery",
               "scientific_acceptance", "independent_scientific_acceptance", "Results",
               "REAL_GE", "model_activation", "complete_runtime_dependency_closure")
CLOSURE_OBLIGATIONS = (
    "adopted_79_source_scientific_kernel_and_loaded_definition_binding",
    "accepted_12_source_supervisor_and_new_worker_dependency_binding",
    "all_deferred_scientific_imports_and_dynamic_load_targets",
    "interpreter_stdlib_extensions_and_transitive_native_dependencies",
    "scientific_worker_entry_same_record_inputs_and_runtime_admission",
)
SCIENTIFIC_SOURCE_BUILD = Path(os.environ.get("TEMP31_SCIENTIFIC_SOURCE_BUILD", "local-temp31-source-build/review/source_build_01"))
ORIGINAL_SCIENTIFIC_SOURCE_BUILD = SCIENTIFIC_SOURCE_BUILD.parent.parent / "source_build_01"
wire = launch.wire


def _accepted_launch():
    wire._require(wire._sha(Path(launch.__file__).read_bytes()) == HANDSHAKE_SHA256,
                  "ACCEPTED_LAUNCH_SOURCE_CHANGED")


def _process_observation(process_handle):
    maximum = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
    wire._require(type(process_handle) is int and 0 < process_handle < maximum,
                  "EXPLICIT_BORROWED_PROCESS_HANDLE_REQUIRED")
    observed = telemetry._WindowsProcessReader()(process_handle)
    wire._require(type(observed) is telemetry.ProcessObservation
                  and all(type(getattr(observed, key)) is int for key in observed.__dataclass_fields__),
                  "EXACT_PROCESS_OBSERVATION_REQUIRED")
    identity = dict(pid=observed.process_id, creation_time_100ns=observed.creation_time_100ns)
    launch._identity(identity)
    return observed


def observe_borrowed_process_identity(process_handle):
    """Query one existing live handle. Its owner retains its lifetime."""
    observed = _process_observation(process_handle)
    wire._require(observed.exit_time_100ns == 0, "LIVE_EXACT_PROCESS_OBSERVATION_REQUIRED")
    identity = dict(pid=observed.process_id, creation_time_100ns=observed.creation_time_100ns)
    return identity


def observe_exited_process_identity(process_handle, expected_identity):
    launch._identity(expected_identity)
    observed = _process_observation(process_handle)
    identity = dict(pid=observed.process_id, creation_time_100ns=observed.creation_time_100ns)
    launch.producer.artifacts._equal(identity, expected_identity, "EXITED_PROCESS_HANDLE_IDENTITY_MISMATCH")
    wire._require(observed.exit_time_100ns >= observed.creation_time_100ns,
                  "POSITIVE_EXIT_TIME_AFTER_CREATION_REQUIRED")
    return dict(identity, exit_time_100ns=observed.exit_time_100ns)


def make_observed_challenge(template_raw, template_sha256, *, identity, session_nonce):
    """Keep the accepted context, binding a fresh session to an observed PID/time."""
    _accepted_launch()
    template = launch._challenge(template_raw, template_sha256)
    body = dict(template, process_identity=dict(identity) if type(identity) is dict else identity,
                session_nonce=session_nonce)
    raw = wire._canonical(body)
    launch._challenge(raw, wire._sha(raw))
    return raw


def _loaded_modules(rows):
    wire._require(type(rows) is list, "LOADED_MODULE_LIST_REQUIRED")
    names = []
    for row in rows:
        wire._require(type(row) is dict and set(row) == {"module", "path", "sha256", "byte_count"}
                      and type(row["module"]) is str and bool(row["module"])
                      and type(row["path"]) is str and Path(row["path"]).is_absolute()
                      and type(row["byte_count"]) is int and row["byte_count"] >= 0,
                      "EXACT_LOADED_MODULE_FILE_REQUIRED")
        wire._digest(row["sha256"])
        names.append(row["module"])
    wire._require(names == sorted(set(names)), "SORTED_UNIQUE_LOADED_MODULES_REQUIRED")


def make_preentry_echo(challenge_raw, challenge_sha256, *, identity, worker_sha256,
                       contract_sha256, loaded_modules, loaded_scientific_sources=None):
    _accepted_launch()
    wire._digest(worker_sha256)
    wire._digest(contract_sha256)
    _loaded_modules(loaded_modules)
    loaded_scientific_sources = [] if loaded_scientific_sources is None else loaded_scientific_sources
    _loaded_modules(loaded_scientific_sources)
    ack_raw = launch.acknowledge_offline_launch_challenge(
        challenge_raw, challenge_sha256, self_identity=identity)
    return dict(schema="CH5_NO_MODEL_PREENTRY_ECHO_V1", scope=SCOPE,
        protocol_source_sha256=wire._sha(Path(__file__).read_bytes()),
        worker_sha256=worker_sha256, contract_sha256=contract_sha256,
        challenge_sha256=challenge_sha256, ack=wire._json(ack_raw),
        observed_identity=dict(identity), loaded_modules=wire._json(wire._canonical(loaded_modules)),
        loaded_scientific_sources=wire._json(wire._canonical(loaded_scientific_sources)),
        scientific_calls=0, **dict.fromkeys(FALSE_FLAGS, False))


def verify_preentry_echo(challenge_raw, challenge_sha256, record, *, worker_sha256, contract_sha256):
    wire._require(type(record) is dict and "observed_identity" in record and "loaded_modules" in record,
                  "PREENTRY_ECHO_RECORD_REQUIRED")
    expected = make_preentry_echo(challenge_raw, challenge_sha256,
        identity=record["observed_identity"], worker_sha256=worker_sha256,
        contract_sha256=contract_sha256, loaded_modules=record["loaded_modules"],
        loaded_scientific_sources=record.get("loaded_scientific_sources"))
    launch.producer.artifacts._equal(record, expected, "PREENTRY_ECHO_MISMATCH")


def runtime_closure_contract(source_files, *, environment_files=None, site_packages=None,
                             scientific_kernel=None, entry_files=None):
    """Record checked protocol files and the still-open scientific closure work."""
    wire._require(type(source_files) is list, "PROTOCOL_SOURCE_FILE_LIST_REQUIRED")
    environment_files = [] if environment_files is None else environment_files
    wire._require(type(environment_files) is list and (site_packages is None
                  or type(site_packages) is str and Path(site_packages).is_absolute()),
                  "EXPLICIT_PROTOCOL_ENVIRONMENT_REQUIRED")
    for rows in (source_files, environment_files):
        _file_rows(rows)
    body = dict(schema="CH5_RUNTIME_DEPENDENCY_CLOSURE_CONTRACT_V1", scope=SCOPE,
        source_scope="PREENTRY_PROTOCOL_IMPORT_SOURCE_READBACK",
        source_files=wire._json(wire._canonical(source_files)),
        environment_files=wire._json(wire._canonical(environment_files)), site_packages=site_packages,
        scientific_kernel=wire._json(wire._canonical(scientific_kernel)),
        open_obligations=list(CLOSURE_OBLIGATIONS), **dict.fromkeys(FALSE_FLAGS, False))
    if entry_files is not None:
        wire._require(type(entry_files) is list and bool(entry_files), "NONEMPTY_ENTRY_FILE_MANIFEST_REQUIRED")
        _file_rows(entry_files)
        body.update(schema="CH5_RUNTIME_DEPENDENCY_CLOSURE_CONTRACT_V2",
                    entry_files=wire._json(wire._canonical(entry_files)))
    return body


def _file_rows(rows):
    paths = []
    for row in rows:
        wire._require(type(row) is dict and set(row) == {"path", "sha256", "byte_count"}
                      and type(row["path"]) is str and Path(row["path"]).is_absolute()
                      and type(row["byte_count"]) is int and row["byte_count"] >= 0,
                      "EXACT_PROTOCOL_SOURCE_FILE_REQUIRED")
        wire._digest(row["sha256"])
        paths.append(os.path.normcase(row["path"]))
    wire._require(paths == sorted(set(paths)), "SORTED_UNIQUE_PROTOCOL_SOURCES_REQUIRED")


def source_inventory(source_root):
    source_root = Path(source_root)
    wire._require(source_root == Path(__file__).absolute().parent.parent,
                  "EXACT_CURRENT_PROTOCOL_SOURCE_ROOT_REQUIRED")
    paths = sorted([*source_root.joinpath("src").rglob("*.py"),
                    *source_root.joinpath("exports").rglob("*.py")], key=lambda p: os.path.normcase(str(p)))
    return _inventory_paths(paths)


def _inventory_paths(paths):
    rows = []
    for path in paths:
        before = _regular_path(path)
        raw = path.read_bytes()
        after = _regular_path(path)
        wire._require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                      == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                      "PROTOCOL_SOURCE_CHANGED_DURING_READ")
        rows.append(dict(path=str(path), byte_count=len(raw), sha256=wire._sha(raw)))
    return rows


def environment_inventory():
    """Pin the explicit isolated interpreter, stdlib and adopted numerical imports."""
    base = Path(sys.base_prefix)
    stdlib = Path(sysconfig.get_path("stdlib"))
    packages = Path(sysconfig.get_path("purelib"))
    paths = {Path(sys.executable)}
    paths.update(base.glob("*.dll"))
    paths.update((base / "DLLs").glob("*.pyd"))
    paths.update((base / "DLLs").glob("*.dll"))
    for current, directories, filenames in os.walk(stdlib):
        directories[:] = [name for name in directories if name not in {"site-packages", "__pycache__", "test", "tests"}]
        paths.update(Path(current) / name for name in filenames if Path(name).suffix.lower() == ".py")
    for name in ("numpy", "scipy", "numpy.libs", "scipy.libs"):
        package = packages / name
        wire._require(package.is_dir(), "ADOPTED_NUMERICAL_PACKAGE_DIRECTORY_REQUIRED")
        for current, directories, filenames in os.walk(package):
            directories[:] = [name for name in directories if name not in {"__pycache__", "test", "tests"}]
            paths.update(Path(current) / name for name in filenames if Path(name).suffix.lower() in {".py", ".pyd", ".dll"})
    distribution = metadata.distribution("charset-normalizer")
    wire._require(distribution.files is not None, "CHARSET_DISTRIBUTION_FILE_RECORD_REQUIRED")
    for relative in distribution.files:
        if Path(relative).suffix.lower() not in {".py", ".pyd", ".dll"}:
            continue
        path = Path(distribution.locate_file(relative)).absolute()
        wire._require(path.is_relative_to(packages) and ".." not in path.parts,
                      "CHARSET_DISTRIBUTION_CODE_OUTSIDE_SITE_PACKAGES")
        paths.add(path)
    return str(packages), _inventory_paths(sorted(paths, key=lambda p: os.path.normcase(str(p))))


def scientific_kernel_inventory(*, source_build=None):
    source_build = SCIENTIFIC_SOURCE_BUILD if source_build is None else Path(source_build)
    wire._require(source_build in (SCIENTIFIC_SOURCE_BUILD, ORIGINAL_SCIENTIFIC_SOURCE_BUILD),
                  "ADOPTED_SCIENTIFIC_SOURCE_BUILD_REQUIRED")
    manifest_raw = (source_build / "SOURCE_MANIFEST.json").read_bytes()
    manifest_sha = wire._sha(manifest_raw)
    wire._require(manifest_sha == "2a991848fa8346c284f8b5e7f792484767566b248f2602e6df4b700184bd3220",
                  "ADOPTED_SCIENTIFIC_MANIFEST_CHANGED")
    manifest = wire._json(manifest_raw)
    closure = wire._json((source_build / "SOURCE_CLOSURE.json").read_bytes())
    root = source_build / "candidate"
    rows = [dict(row, path=str(root / row["path"])) for row in manifest["files"]]
    rows.sort(key=lambda row: os.path.normcase(row["path"]))
    _file_rows(rows)
    wire._require(len(rows) == len(closure["module_paths"]) == 79, "ADOPTED_79_SOURCE_KERNEL_REQUIRED")
    actual = _inventory_paths([Path(row["path"]) for row in rows])
    wire._require(actual == rows, "ADOPTED_SCIENTIFIC_SOURCE_READBACK_MISMATCH")
    return dict(root=str(root), manifest_sha256=manifest_sha, files=rows,
        module_paths={name: str(root / relative) for name, relative in closure["module_paths"].items()})


def verify_runtime_contract(raw, expected_sha256, source_root):
    wire._require(wire._sha(raw) == wire._digest(expected_sha256), "RUNTIME_CONTRACT_DIGEST_MISMATCH")
    body = wire._json(raw)
    wire._require(type(body) is dict and type(body.get("source_files")) is list
                  and bool(body["source_files"]), "NONEMPTY_PROTOCOL_SOURCE_CONTRACT_REQUIRED")
    packages, environment = environment_inventory() if body.get("site_packages") is not None else (None, None)
    kernel_body = body.get("scientific_kernel")
    kernel = (scientific_kernel_inventory(source_build=Path(kernel_body["root"]).parent)
              if kernel_body is not None else None)
    entries = body.get("entry_files")
    if entries is not None:
        wire._require(type(entries) is list and bool(entries), "NONEMPTY_ENTRY_FILE_MANIFEST_REQUIRED")
        _file_rows(entries)
        paths = [Path(row["path"]) for row in entries]
        wire._require(all(path.is_relative_to(Path(source_root).parent / "development") for path in paths),
                      "GENERATED_ENTRY_OUTSIDE_DEVELOPMENT")
        wire._require(_inventory_paths(paths) == entries, "GENERATED_ENTRY_FILE_READBACK_MISMATCH")
    expected = runtime_closure_contract(source_inventory(source_root), environment_files=environment,
        site_packages=packages, scientific_kernel=kernel, entry_files=entries)
    wire._require(raw == wire._canonical(expected), "RUNTIME_CONTRACT_SOURCE_READBACK_MISMATCH")
    return body


def loaded_file_coverage(loaded_modules, contract):
    """Compare observed file identities with the supplied contract inventories."""
    _loaded_modules(loaded_modules)
    kernel = contract.get("scientific_kernel") or {}
    rows = (contract["source_files"] + contract["environment_files"]
            + kernel.get("files", []) + contract.get("entry_files", []))
    declared = {}
    for row in rows:
        key = os.path.normcase(row["path"])
        identity = (row["sha256"], row["byte_count"])
        wire._require(key not in declared or declared[key] == identity, "CONFLICTING_DECLARED_FILE_IDENTITIES")
        declared[key] = identity
    observed, paths = {}, {}
    for row in loaded_modules:
        key = os.path.normcase(row["path"])
        identity = (row["sha256"], row["byte_count"])
        wire._require(key not in observed or observed[key] == identity, "CONFLICTING_LOADED_FILE_IDENTITIES")
        observed[key], paths[key] = identity, row["path"]
    uncovered = sorted(paths[key] for key in observed if key not in declared)
    mismatched = sorted(paths[key] for key in observed if key in declared and observed[key] != declared[key])
    return dict(loaded_module_records=len(loaded_modules), unique_loaded_files=len(observed),
        covered_unique_files=len(observed) - len(uncovered) - len(mismatched),
        uncovered_files=uncovered, mismatched_files=mismatched,
        observed_preentry_file_coverage_complete=not uncovered and not mismatched)


def loaded_module_inventory():
    rows = []
    for name, module in sorted(tuple(sys.modules.items())):
        filename = getattr(module, "__file__", None)
        if not filename:
            continue
        path = Path(filename).absolute()
        if not path.is_file():
            continue
        before = _regular_path(path)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        after = _regular_path(path)
        wire._require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                      == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                      "LOADED_MODULE_FILE_CHANGED")
        rows.append(dict(module=name, path=str(path), sha256=digest, byte_count=after.st_size))
    _loaded_modules(rows)
    return rows


def execute_provincial_preentry_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
