"""Prepare external HA orchestration; public execution remains inadmissible.

No numerical imports, source loading, process launch, permission factory or
scientific threshold is provided here. The private source backend records the
existing boundary calls for a future pinned/admitted worker. Tests exercise
the phase driver with opaque non-scientific substitutes, never this backend.
"""
from dataclasses import dataclass, field
import hashlib
from types import MappingProxyType

from .outer_production_wage_bridge import (
    PendingWageConsumerBinding, _canonical, prepare_pending_wage_consumer_binding,
    require_pending_wage_consumer_ready,
)
from .outer_saved_wage_observation import decode_saved_json
from .outer_runtime_guards import ExternalStateGuard, VerifiedSourceBytes

PHASES = ('initializer', 'hjb', 'kfe', 'aggregate', 'at_tax', 'reply')
LIMITS = tuple((phase, 1) for phase in PHASES)
SCOPE = 'HA_EXTERNAL_SEQUENCE_PREPARATION_NOT_RUNTIME_ADMISSION'
SOURCE_PLAN_KIND = 'STATIC_RELATIVE_IMPORT_CLOSURE_NOT_RUNTIME_ADMISSION'
SOURCE_ROLES = {
    'initializer': 'src/ch5_two_asset_hank/multi_province/temp31_asset_return_initializer.py',
    'hjb': 'src/ch5_two_asset_hank/temp31_netwage_hjb.py',
    'kfe': 'src/ch5_two_asset_hank/matlab_faithful_kfe.py',
    'aggregation': 'exports/matlab_faithful_two_asset_ha.py',
    'adapter': 'src/ch5_two_asset_hank/multi_province/outer_ha_batch_adapter.py',
}


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, init=False)
class PreparedOriginExecution:
    binding: PendingWageConsumerBinding
    request: object
    source_plan: bytes
    execution_sha256: str
    scope: str = field(default=SCOPE, init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    model_activation: bool = field(default=False, init=False)

    def __init__(self, *_args, **_kwargs):
        raise ValueError('ORIGIN_EXECUTION_PREPARATION_FACTORY_REQUIRED')


def prepare_origin_execution(binding, request, source_plan):
    """Bind an existing request without granting permission or importing HA."""
    _require(type(binding) is PendingWageConsumerBinding, 'EXACT_PENDING_BINDING_REQUIRED')
    _require(type(binding.scope) is str and binding.scope == 'PENDING_WAGE_TARGET_ONLY_NOT_PERMISSION'
             and all(getattr(binding, key) is False for key in
                     ('permission_granted', 'consumer_ready', 'scientific_acceptance', 'model_activation')),
             'PENDING_BINDING_CANNOT_ADMIT_RUNTIME')
    checked = prepare_pending_wage_consumer_binding(binding.record, binding.context, binding.entering_snapshot,
        origin_index=binding.origin_index, consumer_manifest=binding.consumer_manifest)
    _require(checked.binding_sha256 == binding.binding_sha256, 'PENDING_BINDING_CHANGED')
    _require(request.context is binding.context and type(request.origin_index) is int
             and request.origin_index == binding.origin_index
             and request.inputs.wage_record is binding.record, 'ORIGINAL_REQUEST_BINDING_REQUIRED')
    inputs = request.inputs
    row = decode_saved_json(binding.entering_snapshot)[binding.origin_index]
    _require(inputs.r_a == row['rah'] and inputs.r_b == row['rb']
             and request.transfer_income == row['Tt'] and request.borrowing_rate_gap == row['rb_gap']
             and type(inputs.origin_index) is int and inputs.origin_index == binding.origin_index
             and inputs.expected_context_id == binding.context.context_id
             and inputs.expected_province_order == binding.context.province_order,
             'ORIGIN_REQUEST_PRICES_OR_CONTEXT_CHANGED')
    _require(inputs.wages.shape == (1,) and inputs.labor_weights.shape == (1,)
             and inputs.wages.flags.writeable is False and inputs.labor_weights.flags.writeable is False
             and inputs.wages[0] == binding.record.effective_wages_by_origin[binding.origin_index]
             and inputs.labor_weights[0] == 1.0, 'ORIGINAL_WAGE_OR_WEIGHT_INPUT_CHANGED')
    source = decode_saved_json(source_plan)
    _require(type(source) is dict and source.get('kind') == SOURCE_PLAN_KIND
             and source.get('runtime_environment_verified') is False
             and source.get('runtime_admitted') is False and source.get('unresolved_relative_imports') == [],
             'STATIC_SOURCE_PLAN_REQUIRED_NOT_ADMISSION')
    _require(type(source.get('source_roles')) is dict and source['source_roles'] == SOURCE_ROLES,
             'EXACT_ORIGINAL_HA_SOURCE_ROLES_REQUIRED')
    _require(type(source.get('files')) is list, 'SOURCE_FILE_IDENTITIES_REQUIRED')
    declaration = _canonical(dict(kind='DECLARED_CONSUMER_SOURCE_MANIFEST_NOT_VERIFIED', files=source['files']))
    _require(declaration == binding.consumer_manifest, 'CONSUMER_SOURCE_DECLARATION_SCOPE_MISMATCH')
    _require(set(SOURCE_ROLES.values()).issubset({p['path'] for p in source['files']}),
             'ORIGINAL_SOURCE_ROLE_MISSING')
    plan = object.__new__(PreparedOriginExecution)
    summary = dict(binding_sha256=binding.binding_sha256, source_plan_sha256=_sha(source_plan),
                   phases=PHASES, phase_limits=LIMITS, scope=SCOPE)
    for key, value in dict(binding=binding, request=request, source_plan=source_plan,
        execution_sha256=_sha(_canonical(summary)), scope=SCOPE, runtime_admitted=False,
        scientific_acceptance=False, model_activation=False).items():
        object.__setattr__(plan, key, value)
    return plan


def execute_origin(plan):
    """Fail before backend construction, imports or any numerical function call."""
    _require(type(plan) is PreparedOriginExecution and type(plan.scope) is str and plan.scope == SCOPE
             and all(getattr(plan, key) is False for key in
                     ('runtime_admitted', 'scientific_acceptance', 'model_activation')),
             'PREPARATION_CANNOT_ADMIT_HA_RUNTIME')
    checked = prepare_origin_execution(plan.binding, plan.request, plan.source_plan)
    _require(checked.execution_sha256 == plan.execution_sha256, 'ORIGIN_EXECUTION_PREPARATION_CHANGED')
    require_pending_wage_consumer_ready(plan.binding)  # Always refuses in this version.
    raise ValueError('HA_SOURCE_BACKEND_AND_FINITE_ADMISSION_NOT_INSTALLED')


class PhaseSequenceStopped(RuntimeError):
    def __init__(self, reason, events, attempted, returned):
        super().__init__(reason)
        self.events = tuple(events)
        self.attempted = MappingProxyType(dict(attempted))
        self.returned = MappingProxyType(dict(returned))


def _drive_origin_phases(backend, request):
    """Private sequencer, not an admission API or a solver callback on O2."""
    events, attempted, returned = [], dict.fromkeys(PHASES, 0), dict.fromkeys(PHASES, 0)
    original_inputs = request.inputs
    def call(phase, *args):
        _require(request.inputs is original_inputs, 'ORIGINAL_INPUT_OBJECT_REPLACED')
        attempted[phase] += 1
        _require(attempted[phase] == 1, 'PHASE_REENTRY_FORBIDDEN')
        events.append(('ATTEMPT', phase))
        value = getattr(backend, phase)(request, *args)
        returned[phase] += 1
        events.append(('RETURN', phase))
        _require(request.inputs is original_inputs, 'ORIGINAL_INPUT_OBJECT_REPLACED')
        backend.check_identity()
        return value
    try:
        backend.prepare(request)
        backend.check_identity()
        initial = call('initializer')
        hjb = call('hjb', initial)
        _require(type(hjb.converged) is bool and hjb.converged, 'ORIGINAL_HJB_NOT_CONVERGED')
        post = hjb.post_convergence_operator.full
        density = call('kfe', post)
        aggregates = call('aggregate', hjb, density)
        at_tax = call('at_tax', aggregates, density)
        reply = call('reply', hjb, aggregates, at_tax)
        _require(all(attempted[p] == returned[p] == 1 for p in PHASES), 'INCOMPLETE_ORIGIN_PHASES')
        return reply, tuple(events)
    except Exception as error:
        # No retry, substitute output, operator switch or acceptance conversion.
        raise PhaseSequenceStopped(str(error), events, attempted, returned) from error


def _array_identity(array):
    return dict(shape=tuple(array.shape), dtype=array.dtype.str, sha256=_sha(array.tobytes(order='A')))


def _grid_identity(grid):
    return {key: _array_identity(getattr(grid, key)) for key in ('b', 'a', 'z', 'switch_matrix')}


def _input_identity(inputs):
    return dict(r_a=inputs.r_a, r_b=inputs.r_b, origin_index=inputs.origin_index,
        expected_context_id=inputs.expected_context_id, expected_province_order=inputs.expected_province_order,
        wage_record_object=id(inputs.wage_record), wages=_array_identity(inputs.wages),
        labor_weights=_array_identity(inputs.labor_weights))


class _OriginalHABackend:
    """Dormant adapter for future source-verified, admitted original modules.

    No loader/admission factory instantiates this class in this version. Its
    presence is not a claim of environment, Job or source closure validation.
    """
    def __init__(self, modules, np, grid, params, numerics, binding, *,
                 source_root, expected_consumer_manifest_sha256):
        self.modules, self.np, self.grid = modules, np, grid
        self.params, self.numerics, self.binding = params, numerics, binding
        self.source_root = source_root
        self.expected_consumer_manifest_sha256 = expected_consumer_manifest_sha256
        self.inputs = None

    def prepare(self, request):
        self.inputs = request.inputs
        self.request = request
        self.consumption_snapshot = None
        self.source_guard = VerifiedSourceBytes.capture(self.source_root,
            self.binding.consumer_manifest, self.expected_consumer_manifest_sha256)
        self.state_guard = ExternalStateGuard.capture(request=request, grid=self.grid,
            params=self.params, numerics=self.numerics, modules=self.modules, np=self.np, binding=self.binding)
        self.input_before = _input_identity(self.inputs)
        self.state = decode_saved_json(self.binding.entering_snapshot)[request.origin_index]
        self.grid_before = _grid_identity(self.grid)
        self.grid_objects = tuple(getattr(self.grid, key) for key in ('b', 'a', 'z', 'switch_matrix'))
        self.grid_sha256 = _sha(_canonical(self.grid_before))
        _require(self.grid_sha256 == self.binding.context.grid_sha256, 'ACTUAL_GRID_BYTES_NOT_BOUND')

    def check_identity(self):
        self.state_guard.check(request=self.request, grid=self.grid, params=self.params,
            numerics=self.numerics, modules=self.modules, np=self.np, binding=self.binding)
        self.source_guard.check()
        _require(_grid_identity(self.grid) == self.grid_before
                 and all(getattr(self.grid, key) is array for key, array in
                         zip(('b', 'a', 'z', 'switch_matrix'), self.grid_objects)), 'ORIGINAL_GRID_CHANGED')
        _require(self.request.inputs is self.inputs and _input_identity(self.inputs) == self.input_before,
                 'ORIGINAL_INPUT_DATA_OR_RECORD_CHANGED')

    def initializer(self, request):
        return self.modules['initializer'].temp31_asset_return_initial_arrays(
            self.state, self.grid, self.params, self.inputs,
            resource_convention='V010_TOTAL_WEALTH_NUMERICAL_INITIAL_GUESS')

    def hjb(self, request, initial):
        return self.modules['hjb'].solve_temp31_netwage_hjb(self.grid, self.params, self.inputs,
            initial[0], initial[1], request.transfer_income, request.borrowing_rate_gap, self.numerics)

    def kfe(self, request, post):
        before = {key: _array_identity(getattr(post, key)) for key in ('data', 'indices', 'indptr')}
        result = self.modules['kfe'].solve_matlab_faithful_stationary_kfe(post,
            shape=(self.grid.b.size, self.grid.a.size, self.grid.z.size),
            db=float(self.grid.b[1]-self.grid.b[0]), da=float(self.grid.a[1]-self.grid.a[0]))
        _require(before == {key: _array_identity(getattr(post, key))
                            for key in ('data', 'indices', 'indptr')}, 'FORMAL_POST_INPUT_CHANGED')
        _require(post.shape == result.original_operator.shape
                 and before == {key: _array_identity(getattr(result.original_operator, key))
                                for key in ('data', 'indices', 'indptr')}, 'FORMAL_POST_RETURN_LINEAGE_CHANGED')
        return result

    def aggregate(self, request, hjb, density):
        aggregates = self.modules['aggregation'].aggregate_stationary_household(
            self.grid, hjb.consumption, hjb.labor, density.density)
        from .outer_consumption_snapshot import capture_consumption_snapshot
        self.consumption_snapshot = capture_consumption_snapshot(
            request, hjb.consumption, density.density, density.cell_weight,
            self.grid_sha256, np=self.np)
        return aggregates

    def at_tax(self, request, aggregate, kfe):
        np, grid, state, density = self.np, self.grid, self.state, kfe.density
        effective = self.modules['aggregation'].matlab_faithful_illiquid_return(
            grid.a, grid.a[-1], float(state['rah']))
        at_tax = aggregate.a_ss*float(state['rah'])-float(
            np.sum(grid.a[None,:,None]*effective[None,:,None]*density)*kfe.cell_weight)
        return at_tax

    def reply(self, request, hjb, aggregates, at_tax):
        _require(request.inputs is self.inputs, 'ORIGINAL_INPUT_OBJECT_REPLACED')
        _require(self.consumption_snapshot is not None
                 and self.consumption_snapshot.request is request,
                 'RAW_CONSUMPTION_SNAPSHOT_REQUIRED')
        return self.modules['adapter'].OriginHouseholdReply(request, self.inputs, self.inputs,
            self.grid_sha256, aggregates.c_ss, aggregates.l_ss, aggregates.a_ss, aggregates.b_ss,
            at_tax, hjb.converged, consumption_snapshot=self.consumption_snapshot)
