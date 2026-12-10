"""First-round startup data and native input reconstruction."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

from dataclasses import asdict, dataclass, field
import base64
import os
from pathlib import Path
import sys
from types import CodeType, FunctionType

from . import outer_provincial_request_bridge as bridge
from .outer_runtime_guards import VerifiedSourceBytes
from .outer_source_module_binding import _code_sha

wire = bridge.wire
SCHEMA = "CH5_PROVINCIAL_INITIAL_WORKER_STARTUP_DATA_V1"
SCOPE = "INITIAL_PROVINCIAL_INPUT_REHYDRATION"
FALSE_FLAGS = ("runtime_admitted", "consumer_ready", "scientific_acceptance",
               "independent_scientific_acceptance", "Results", "REAL_GE", "model_activation")
PIN_FIELDS = ("transport_sha256", "source_manifest_sha256", "worker_source_sha256",
              "source_root_sha256", "context_sha256", "parameters_sha256", "controls_sha256")


def _root_identity(source_root):
    root = Path(source_root)
    wire._require(root.is_absolute() and ".." not in root.parts,
                  "WORKER_ABSOLUTE_SOURCE_ROOT_REQUIRED")
    return wire._sha(os.path.normcase(str(root)).encode("utf-8"))


def _check_extension(expected_sha256):
    expected = wire._digest(expected_sha256)
    wire._require(wire._sha(Path(__file__).read_bytes()) == expected,
                  "WORKER_EXTENSION_SOURCE_MISMATCH")


def _source_binding(declaration, context, source_root, expected_manifest_sha256):
    wire._require(context.binding_context.entering_iteration == 1,
                  "FIRST_ITERATION_STARTUP_REQUIRED")
    wire._require(wire._sha(declaration) == expected_manifest_sha256
                  == context.binding_context.source_bundle_sha256,
                  "WORKER_KERNEL_SOURCE_MISMATCH")
    verified = VerifiedSourceBytes.capture(source_root, declaration, expected_manifest_sha256)
    prefix = bridge.__package__.split(".")[0] + "."
    for name, module in tuple(sys.modules.items()):
        filename = getattr(module, "__file__", None)
        if name == __name__ or not name.startswith(prefix) or filename is None:
            continue
        path = Path(filename).resolve()
        wire._require(verified.root in path.parents, "WORKER_MODULE_SOURCE_ROOT_MISMATCH")
        relative = path.relative_to(verified.root).as_posix()
        wire._require(relative in verified.files and path.read_bytes() == verified.files[relative],
                      "WORKER_MODULE_SOURCE_PIN_MISMATCH")
    compiled_modules = {}
    code_pins = []
    functions = (bridge.prepare_provincial_worker_inputs, wire.decode_provincial_input_transport,
                 bridge._assemble_checked_provincial_requests, bridge.adapter.prepare_household_batch,
                 bridge.supplied_initial_net_wage_record)
    for function in functions:
        wire._require(type(function) is FunctionType, "WORKER_FUNCTION_CODE_MISMATCH")
        owner = sys.modules[function.__module__]
        wire._require(function.__globals__ is vars(owner)
                      and vars(owner).get(function.__name__) is function,
                      "WORKER_FUNCTION_CODE_MISMATCH")
        path = Path(owner.__file__).resolve()
        wire._require(Path(function.__code__.co_filename).resolve() == path,
                      "WORKER_FUNCTION_CODE_MISMATCH")
        relative = path.relative_to(verified.root).as_posix()
        filename = function.__code__.co_filename
        if filename not in compiled_modules:
            compiled_modules[filename] = compile(verified.files[relative], filename, "exec",
                                                 dont_inherit=True, optimize=0)
        expected = next((code for code in compiled_modules[filename].co_consts
                         if type(code) is CodeType and code.co_name == function.__name__), None)
        loaded_sha = _code_sha(function.__code__)
        wire._require(expected is not None and _code_sha(expected) == loaded_sha,
                      "WORKER_FUNCTION_CODE_MISMATCH")
        code_pins.append(dict(source_path=relative, function=function.__name__, code_sha256=loaded_sha))
    return verified, tuple(code_pins)


def encode_provincial_worker_startup(bundle, *, source_root, expected_worker_source_sha256):
    """Bind a complete existing input bundle at the outgoing data boundary."""
    _check_extension(expected_worker_source_sha256)
    wire._require(type(bundle) is bridge.PreparedProvincialRequestBundle,
                  "ORIGINAL_PROVINCIAL_REQUEST_BUNDLE_REQUIRED")
    batch = bundle.candidate_batch
    source_sha = batch.context.binding_context.source_bundle_sha256
    declaration = next(c.data for c in batch.components if c.role == "source_declaration")
    _source_binding(declaration, batch.context, source_root, source_sha)
    bridge.validate_provincial_request_bundle(bundle)
    document = dict(
        schema=SCHEMA, scope=SCOPE, transport_sha256=batch.transport_sha256,
        source_manifest_sha256=source_sha, worker_source_sha256=expected_worker_source_sha256,
        source_root_sha256=_root_identity(source_root),
        context_sha256=wire._sha(wire._canonical(asdict(batch.context))),
        parameters_sha256=bundle.expected_parameters_sha256,
        controls_sha256=bundle.expected_controls_sha256,
        source_manifest_b64=base64.b64encode(declaration).decode("ascii"),
        source_manifest_bytes=len(declaration),
        **dict.fromkeys(FALSE_FLAGS, False),
    )
    return wire._bytes(wire._canonical(document))


@dataclass(frozen=True, init=False)
class PreparedProvincialWorkerInputs:
    bundle: bridge.PreparedProvincialRequestBundle
    requests: tuple
    verified_source: VerifiedSourceBytes
    function_code_pins: tuple
    startup_raw: bytes
    startup_sha256: str
    runtime_admitted: bool = field(default=False, init=False)
    consumer_ready: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    independent_scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError("WORKER_INPUT_REHYDRATION_FACTORY_REQUIRED")


def rehydrate_provincial_worker_startup(
    startup_raw, transport_raw, *, expected_startup_sha256, expected_transport_sha256,
    expected_source_manifest_sha256, expected_worker_source_sha256, expected_context, source_root,
):
    """Verify startup bytes and construct the original 31-request tuple once.

    Source roots belong to this receiving boundary. The adopted input context
    retains its original lineage. Finite admission belongs to a later contract.
    """
    wire._bytes(startup_raw)
    wire._require(wire._sha(startup_raw) == wire._digest(expected_startup_sha256),
                  "STARTUP_DIGEST_MISMATCH")
    wire._bytes(transport_raw)
    wire._require(wire._sha(transport_raw) == wire._digest(expected_transport_sha256),
                  "TRANSPORT_DIGEST_MISMATCH")
    document = wire._json(startup_raw)
    wire._require(type(document) is dict
                  and set(document) == {"schema", "scope", "source_manifest_b64",
                                        "source_manifest_bytes", *PIN_FIELDS, *FALSE_FLAGS}
                  and document["schema"] == SCHEMA and document["scope"] == SCOPE,
                  "EXACT_PROVINCIAL_STARTUP_REQUIRED")
    wire._require(all(document[flag] is False for flag in FALSE_FLAGS),
                  "UNADMITTED_STARTUP_REQUIRED")
    wire._require(wire._canonical(document) == startup_raw, "CANONICAL_STARTUP_REQUIRED")
    for name in PIN_FIELDS:
        wire._digest(document[name])
    _check_extension(expected_worker_source_sha256)
    wire._require(document["worker_source_sha256"] == expected_worker_source_sha256,
                  "WORKER_EXTENSION_SOURCE_MISMATCH")
    wire._require(document["source_manifest_sha256"] == wire._digest(expected_source_manifest_sha256)
                  == expected_context.binding_context.source_bundle_sha256,
                  "WORKER_KERNEL_SOURCE_MISMATCH")
    wire._require(document["transport_sha256"] == expected_transport_sha256,
                  "WORKER_TRANSPORT_BINDING_MISMATCH")
    wire._require(document["source_root_sha256"] == _root_identity(source_root),
                  "WORKER_SOURCE_ROOT_MISMATCH")
    wire._require(document["context_sha256"] == wire._sha(wire._canonical(asdict(expected_context))),
                  "WORKER_CONTEXT_MISMATCH")
    declaration = wire._unbase64(document["source_manifest_b64"], document["source_manifest_bytes"])
    verified, code_pins = _source_binding(
        declaration, expected_context, source_root, expected_source_manifest_sha256
    )
    bundle = bridge.prepare_provincial_worker_inputs(
        transport_raw, expected_transport_sha256=expected_transport_sha256,
        expected_context=expected_context, expected_parameters_sha256=document["parameters_sha256"],
        expected_controls_sha256=document["controls_sha256"],
    )
    actual_declaration = next(c.data for c in bundle.candidate_batch.components
                              if c.role == "source_declaration")
    wire._require(actual_declaration == declaration, "WORKER_SOURCE_COMPONENT_MISMATCH")
    result = object.__new__(PreparedProvincialWorkerInputs)
    values = dict(bundle=bundle, requests=bundle.household_batch.requests, function_code_pins=code_pins,
                  verified_source=verified, startup_raw=startup_raw,
                  startup_sha256=expected_startup_sha256, **dict.fromkeys(FALSE_FLAGS, False))
    for name, value in values.items():
        object.__setattr__(result, name, value)
    return result
