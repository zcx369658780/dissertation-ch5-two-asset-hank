"""Apply retained calibration feedback to a supplied corrected-capital turn.

The source feedback function is reused directly to prepare immutable candidate
states from a completed supplied outer turn.
"""
from dataclasses import dataclass, field
from typing import Mapping

from .outer_capital_one_turn import OwnedCapitalOuterTurn
from . import outer_one_turn as turn


@dataclass(frozen=True)
class PreparedOuterCalibration:
    completed_turn: OwnedCapitalOuterTurn
    max_nk_gap: float
    steady_state: bool
    next_state: tuple[Mapping[str, object], ...]
    actions: tuple
    scope: str = field(default='SUPPLIED_OUTER_CALIBRATION_NOT_MODEL_EXECUTION', init=False)
    runtime_admitted: bool = field(default=False, init=False)
    scientific_acceptance: bool = field(default=False, init=False)
    Results: bool = field(default=False, init=False)
    REAL_GE: bool = field(default=False, init=False)


def prepare_owned_capital_calibration(completed_turn, *, max_nk_gap, steady_state):
    """Copy supplied next-state rows and reuse steady_state._adapt unchanged.

    The caller supplies the source convergence statistic and retains
    responsibility for its provenance.
    """
    turn._require(type(completed_turn) is OwnedCapitalOuterTurn,
                  'CORRECTED_CAPITAL_COMPLETED_TURN_REQUIRED')
    turn._require(type(steady_state) is bool, 'EXACT_STEADY_STATE_BOOL_REQUIRED')
    gap = turn._number(max_nk_gap)
    turn._require(gap >= 0, 'NONNEGATIVE_SOURCE_CAPITAL_GAP_REQUIRED')
    rows = [dict(row) for row in completed_turn.assembly.next_state]
    order = completed_turn.assembly.context.province_order
    turn._require(tuple(row.get('name') for row in rows) == order,
                  'CALIBRATION_PROVINCE_AXIS_MISMATCH')
    # Disabled feedback still returns the original before/after action record.
    required = ('Zt', 'GovInv')
    if gap < 0.1 and steady_state:
        required += ('Yt', 'Yt0', 'Kt', 'Lt', 'alpha', 'ra', 'ramin', 'ramax')
    for row in rows:
        turn._require(all(key in row for key in required), 'CALIBRATION_SOURCE_FIELDS_REQUIRED')
        values = {key: turn._number(row[key]) for key in required}
        turn._require(values['Zt'] > 0 and values['GovInv'] >= 0,
                      'VALID_CALIBRATION_CAPITAL_AND_PRODUCTIVITY_REQUIRED')
        if gap < 0.1 and steady_state:
            turn._require(values['Yt0'] > 0 and values['Kt'] > 0 and values['Lt'] > 0
                          and 0 < values['alpha'] < 1 and values['ramin'] <= values['ramax'],
                          'VALID_CALIBRATION_TARGET_AND_FACTOR_LEVELS_REQUIRED')

    from .steady_state import _adapt

    adapted, actions = _adapt(rows, gap, steady_state)
    for row in adapted:
        turn._require(turn._number(row['Zt']) > 0 and turn._number(row['GovInv']) >= 0,
                      'FINITE_POSITIVE_CALIBRATION_RESULT_REQUIRED')
    return PreparedOuterCalibration(completed_turn, gap, steady_state,
                                    tuple(turn._freeze(row) for row in adapted), actions)
