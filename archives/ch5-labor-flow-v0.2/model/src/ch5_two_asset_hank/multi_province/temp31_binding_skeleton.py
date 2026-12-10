"""Inert TEMP31 wiring contracts with opaque stub tokens, never live HA.

This module imports only the standard library. It neither hashes real model
inputs nor verifies scientific results: fingerprints and diagnostics here are
claims in explicit stub fixtures. No callable solver dependency is accepted.
The existing scientific modules, formulas, prices and grid are untouched.
"""
from __future__ import annotations

from dataclasses import dataclass, field

STUB_ONLY = 'STUB_ONLY_NOT_SCIENTIFIC_ACCEPTANCE'
ORIGINAL_OPERATOR_STUB = 'ORIGINAL_POST_OPERATOR_STUB_CHECK'
UNSCALED_STATS = 'HOUSEHOLD_STATS_UNSCALED_BY_POPULATION'
FROZEN_GRID_SHAPE = (20, 20, 2)
FROZEN_GRID_AXES = ('b', 'a', 'z')


class BindingBlocked(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise BindingBlocked(code)


def _text(value: object) -> bool:
    return type(value) is str and bool(value.strip())


def _sha256_identity(value: object) -> None:
    _require(type(value) is str and len(value) == 64
             and all(c in '0123456789abcdef' for c in value),
             'INVALID_SHA256_IDENTITY')


def _tokens(value: object, count: int) -> None:
    _require(type(value) is tuple and len(value) == count
             and all(_text(token) for token in value),
             'OPAQUE_TOKEN_VECTOR_REQUIRED')


@dataclass(frozen=True)
class BindingContext:
    context_id: str
    province_order: tuple[str, ...]
    entering_iteration: int
    snapshot_sha256: str
    source_bundle_sha256: str
    grid_sha256: str
    grid_shape: tuple[int, int, int] = FROZEN_GRID_SHAPE
    grid_axes: tuple[str, str, str] = FROZEN_GRID_AXES

    def __post_init__(self) -> None:
        _require(_text(self.context_id), 'INVALID_CONTEXT_ID')
        order = self.province_order
        _require(type(order) is tuple and len(order) >= 2
                 and all(_text(name) for name in order)
                 and len(set(order)) == len(order), 'INVALID_PROVINCE_ORDER')
        _require(type(self.entering_iteration) is int and self.entering_iteration >= 1,
                 'INVALID_ITERATION')
        for value in (self.snapshot_sha256, self.source_bundle_sha256, self.grid_sha256):
            _sha256_identity(value)
        _require(type(self.grid_shape) is tuple and self.grid_shape == FROZEN_GRID_SHAPE
                 and all(type(n) is int for n in self.grid_shape)
                 and type(self.grid_axes) is tuple and self.grid_axes == FROZEN_GRID_AXES,
                 'GRID_METADATA_MISMATCH')


@dataclass(frozen=True)
class StubWageEvidence:
    context: BindingContext
    kind: str
    generated_after_iteration: int | None
    wage_tokens: tuple[str, ...]
    tax_treatment: str = 'NET_ONCE'
    scope: str = field(default=STUB_ONLY, init=False)

    def __post_init__(self) -> None:
        _require(type(self.context) is BindingContext, 'INVALID_CONTEXT')
        _require(type(self.kind) is str
                 and self.kind in {'LATER_NET_STUB', 'NUMERICAL_INITIAL_GUESS_STUB'},
                 'WAGE_KIND_NOT_SUPPORTED')
        _tokens(self.wage_tokens, len(self.context.province_order))
        _require(_text(self.tax_treatment) and self.tax_treatment == 'NET_ONCE', 'NET_WAGE_REQUIRED')
        if self.kind == 'NUMERICAL_INITIAL_GUESS_STUB':
            _require(self.context.entering_iteration == 1
                     and self.generated_after_iteration is None, 'WAGE_ITERATION_MISMATCH')
        else:
            _require(type(self.generated_after_iteration) is int
                     and self.context.entering_iteration >= 2
                     and self.generated_after_iteration == self.context.entering_iteration - 1,
                     'WAGE_ITERATION_MISMATCH')


@dataclass(frozen=True)
class StubOriginCall:
    context: BindingContext
    origin: str
    origin_index: int
    wage_token: str

    def __post_init__(self) -> None:
        _require(type(self.context) is BindingContext, 'INVALID_CONTEXT')
        _require(type(self.origin_index) is int
                 and 0 <= self.origin_index < len(self.context.province_order)
                 and self.context.province_order[self.origin_index] == self.origin,
                 'ORIGIN_INDEX_MISMATCH')
        _require(_text(self.wage_token), 'OPAQUE_TOKEN_VECTOR_REQUIRED')


@dataclass(frozen=True)
class StubQualification:
    hjb_converged: bool
    original_stationarity_passed: bool | None
    density_passed: bool | None
    basis: str

    def __post_init__(self) -> None:
        _require(type(self.hjb_converged) is bool
                 and (self.original_stationarity_passed is None
                      or type(self.original_stationarity_passed) is bool)
                 and (self.density_passed is None or type(self.density_passed) is bool),
                 'INVALID_QUALIFICATION_FLAG')
        _require(_text(self.basis), 'INVALID_QUALIFICATION_BASIS')


@dataclass(frozen=True)
class StubOriginResult:
    request: StubOriginCall
    # Ct, effective household Lt, At, Bt, AtTax: labels, never model values.
    statistic_tokens: tuple[str, str, str, str, str]
    qualification: StubQualification
    post_grid_sha256: str
    units: str = UNSCALED_STATS

    def __post_init__(self) -> None:
        _require(type(self.request) is StubOriginCall, 'INVALID_ORIGIN_CALL')
        _require(type(self.qualification) is StubQualification, 'INVALID_STUB_QUALIFICATION')
        _tokens(self.statistic_tokens, 5)
        _sha256_identity(self.post_grid_sha256)
        _require(_text(self.units), 'INVALID_UNITS_LABEL')


@dataclass(frozen=True)
class StubBackend:
    """Precomputed reply data only: no function, plugin, or solver dispatch."""
    replies: tuple[StubOriginResult, ...]

    def __post_init__(self) -> None:
        _require(type(self.replies) is tuple
                 and all(type(row) is StubOriginResult for row in self.replies),
                 'STUB_REPLIES_REQUIRED')


@dataclass(frozen=True)
class StubBatch:
    """A complete routing fixture, explicitly never a scientific certificate."""
    context: BindingContext
    wage_evidence: StubWageEvidence
    rows: tuple[StubOriginResult, ...]
    scope: str = field(default=STUB_ONLY, init=False)
    real_execution_enabled: bool = field(default=False, init=False)
    formal_ha_accepted: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        _require(type(self.context) is BindingContext, 'INVALID_CONTEXT')
        _require(type(self.wage_evidence) is StubWageEvidence, 'INVALID_WAGE_EVIDENCE')
        _require(self.wage_evidence.context == self.context, 'WAGE_CONTEXT_MISMATCH')
        order = self.context.province_order
        _require(type(self.rows) is tuple and len(self.rows) == len(order), 'INCOMPLETE_BATCH')
        _require(all(type(row) is StubOriginResult for row in self.rows), 'STUB_REPLIES_REQUIRED')
        labels = tuple(row.request.origin for row in self.rows)
        _require(len(set(labels)) == len(labels), 'DUPLICATE_ORIGIN')
        _require(labels == order, 'ORIGIN_ORDER_MISMATCH')
        for index, row in enumerate(self.rows):
            expected = StubOriginCall(self.context, order[index], index,
                                      self.wage_evidence.wage_tokens[index])
            _require(row.request == expected, 'REPLY_IDENTITY_MISMATCH')
            _require(row.post_grid_sha256 == self.context.grid_sha256, 'GRID_IDENTITY_MISMATCH')
            _require(row.units == UNSCALED_STATS, 'UNSCALED_HOUSEHOLD_STATS_REQUIRED')
            q = row.qualification
            _require(q.hjb_converged is True and q.original_stationarity_passed is True
                     and q.density_passed is True and q.basis == ORIGINAL_OPERATOR_STUB,
                     'STRICT_STUB_QUALIFICATION_REQUIRED')


def build_stub_batch(
    context: BindingContext,
    wage_evidence: StubWageEvidence,
    *,
    backend: StubBackend | None = None,
    mode: str = 'DISABLED',
) -> StubBatch:
    """Check a complete opaque fixture; never call a producer, HA or callback."""
    _require(_text(mode) and mode == STUB_ONLY, 'REAL_EXECUTION_DISABLED')
    _require(type(backend) is StubBackend, 'STUB_BACKEND_REQUIRED')
    return StubBatch(context, wage_evidence, backend.replies)


def require_real_execution(**_untrusted_flags: object) -> None:
    """No environment value, boolean or injected dependency can activate HA."""
    raise BindingBlocked('REAL_EXECUTION_DISABLED')
