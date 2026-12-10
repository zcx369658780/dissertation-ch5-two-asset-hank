"""Select corrected capital ownership for supplied outer-turn assembly.

This is the selected forward outer-capital entry. Historical MATLAB-literal
controllers/allocators remain unchanged. No scientific producer is dispatched.
"""
from dataclasses import dataclass, field

from . import outer_one_turn as turn
from .outer_capital_ownership import CapitalOwnershipInputs, CapitalOwnershipLedger, allocate_capital_ownership


@dataclass(frozen=True)
class PreparedOwnedCapitalStage:
    stage: turn.SuppliedCapitalStage
    ledger: CapitalOwnershipLedger
    entering_snapshot: bytes
    scope: str = field(default='CORRECTED_CAPITAL_STAGE_NOT_PRODUCER_EXECUTION', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)


def prepare_owned_capital_stage(household_batch, scales, *, units):
    """Use per-H At and household H, never employment pH; private K excludes G."""
    turn._require(type(scales) is turn.A1ScaleLedger and type(units) is turn.HouseholdFiscalUnits,
                  'EXACT_CAPITAL_SCALE_AND_UNIT_DECLARATIONS_REQUIRED')
    units.__post_init__()
    turn._require(units.h_unit_id == scales.h_unit_id, 'CAPITAL_H_UNIT_MISMATCH')
    values = turn._household_view(household_batch, scales)
    rows = turn._json(scales.entering_snapshot)
    order = scales.context.province_order
    turn._require(type(rows) is list and len(rows) == len(order)
                  and all(isinstance(row, dict) and row.get('name') == order[i]
                          and all(key in row for key in ('N', 'ra', 'inter_prv_ratio', 'GovInv'))
                          for i, row in enumerate(rows)), 'COMPLETE_CAPITAL_ENTERING_STATE_REQUIRED')
    h = tuple(turn._number(row['N']) for row in rows)
    turn._require(h == scales.household_h_by_origin, 'CAPITAL_SNAPSHOT_H_CHANGED')
    ledger = allocate_capital_ownership(CapitalOwnershipInputs(order, values['at'], h,
        tuple(row['inter_prv_ratio'] for row in rows), tuple(row['ra'] for row in rows), tuple(row['GovInv'] for row in rows)))
    stage = turn.SuppliedCapitalStage(scales.context, units, h, values['at'], ledger.inputs.entering_firm_ra,
        ledger.inputs.inter_province_ratio, ledger.private_capital_by_destination, ledger.household_rah_next)
    return PreparedOwnedCapitalStage(stage, ledger, scales.entering_snapshot)


@dataclass(frozen=True)
class OwnedCapitalOuterTurn:
    assembly: turn.OuterOneTurnAssembly
    capital: PreparedOwnedCapitalStage
    scope: str = field(default='CORRECTED_CAPITAL_SUPPLIED_OUTER_TURN_NOT_MODEL_EXECUTION', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)


def assemble_owned_capital_outer_one_turn(*, household_batch, scales, labor, capital, firms, wage, monetary, units):
    """Accept only the adopted ownership semantics, then reuse existing assembly.

    Firms add government stock once. The original fiscal-surplus diagnostic
    remains unrestricted; no balanced-government-budget target is introduced.
    """
    turn._require(type(capital) is PreparedOwnedCapitalStage, 'CORRECTED_CAPITAL_STAGE_REQUIRED')
    capital.ledger.check()
    expected = prepare_owned_capital_stage(household_batch, scales, units=units)
    turn._require(capital == expected and capital.runtime_admitted is capital.scientific_acceptance is False,
                  'CORRECTED_CAPITAL_STAGE_HANDOFF_CHANGED')
    assembly = turn.assemble_precomputed_outer_one_turn(household_batch, scales, labor, capital.stage,
        firms, wage, monetary, units=units)
    turn._require(tuple(row['Kt'] for row in assembly.next_state) == capital.ledger.total_capital_by_destination,
                  'GOVERNMENT_CAPITAL_MUST_BE_ADDED_EXACTLY_ONCE')
    return OwnedCapitalOuterTurn(assembly, capital)
