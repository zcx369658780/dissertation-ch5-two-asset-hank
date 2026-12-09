"""Synthetic regression checks for the isolated final-C arithmetic component."""

import ast
from dataclasses import FrozenInstanceError, replace
import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/ch5_two_asset_hank/multi_province/outer_final_c_diagnostics.py'
PROJECT_CALLS = set()
ROOT_PREFIX = str(ROOT).replace('\\', '/').lower() + '/'


def record_project_calls(frame, event, argument):
    if event == 'call':
        path = frame.f_code.co_filename.replace('\\', '/').lower()
        if path.startswith(ROOT_PREFIX):
            PROJECT_CALLS.add(path)


MODEL_MODULES_BEFORE_LOAD = {name for name in sys.modules if name.startswith('ch5_two_asset_hank')}
SPEC = importlib.util.spec_from_file_location('_synthetic_final_c_diagnostics', SOURCE)
COMPONENT = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = COMPONENT
SPEC.loader.exec_module(COMPONENT)
IMPORTED_MODEL_MODULES = {
    name for name in sys.modules if name.startswith('ch5_two_asset_hank')
} - MODEL_MODULES_BEFORE_LOAD


def synthetic_inputs(**changes):
    values = {
        'C': (1.0, 2.0), 'g': (0.5, 0.5), 'Z': (1.0, 2.0),
        'cell_weight': 1.0, 'W_in': 4.0,
        'gamma_H': 2.0, 'phi_H': 1.0, 'alphac_H': 1.0, 'alphal_H': 1.0,
        'q_raw': 3.0, 'H': 2.0, 'p': 0.5, 'W': 4.0,
        'gamma_K': 2.0, 'nu_K': 1.0, 'alpha_l': 1.0,
        'v': (2.0, 4.0), 'L_A1': (1.0, 2.0),
        'input_labor_weight': 1.0,
        'final_c': True, 'cell_alignment': True, 'measure_contract': True,
        'foc_contract': True, 'q_raw_contract': True,
        'labor_comparison_contract': True, 'income_contract': True,
        'a1_column_contract': True, 'outer_contract': True,
    }
    values.update(changes)
    declarations = tuple((name, COMPONENT.DeclaredValue(
        value, 'PROVEN', 'synthetic-origin', 'synthetic-record',
        'explicit synthetic hand-check fixture',
    )) for name, value in values.items())
    return COMPONENT.FinalCDiagnosticInputs(
        'synthetic-origin', 'synthetic-record', 'synthetic',
        'synthetic-labor', 'synthetic-income', 'synthetic-scale', declarations,
    )


def change_declaration(inputs, name, **changes):
    declarations = tuple((key, replace(value, **changes) if key == name else value)
                         for key, value in inputs.declarations)
    return replace(inputs, declarations=declarations)


def omit(inputs, *names):
    return replace(inputs, declarations=tuple(
        item for item in inputs.declarations if item[0] not in names))


def evaluate(inputs):
    return COMPONENT.evaluate_declared_final_c_diagnostics(inputs)


def synthetic_links():
    values = {
        'consumer_manifest': 'synthetic-consumer-v1',
        'parameter_file': 'synthetic-parameters-v1',
        'household_inputs': ('synthetic-household-entering-price', 4.0, 1.0),
        'grid': ('synthetic-grid-v1', ('b', 'a', 'z'), (1, 1, 2)),
        'final_policy': ('final-consumption-policy', 'same-policy-density'),
        'kernel_parameters': (2.0, 1.0),
        'outer_prices': ('synthetic-outer-entering-price', 4.0),
        'population_scale': (2.0, 0.5, 'synthetic-scale'),
        'income_units': ('synthetic-income', 'annual'),
        'labor_units': ('synthetic-labor', 'synthetic-scale'),
    }
    return tuple(COMPONENT.DeclaredRecordLink(name,
        COMPONENT.DeclaredValue(value, 'PROVEN', 'synthetic-origin',
                               'synthetic-record', 'synthetic expected boundary'),
        COMPONENT.DeclaredValue(value, 'PROVEN', 'synthetic-origin',
                               'synthetic-record', 'synthetic supplied boundary'),
    ) for name, value in values.items())


def change_link(links, name, **changes):
    return tuple(replace(link, supplied=replace(link.supplied, **changes))
                 if link.name == name else link for link in links)


def evaluate_links(inputs=None, links=None):
    return COMPONENT.evaluate_declared_bound_final_c_diagnostics(
        synthetic_inputs() if inputs is None else inputs,
        links=synthetic_links() if links is None else links,
    )


class FinalCDiagnosticTests(unittest.TestCase):
    def test_binding_complete_matches_preserve_existing_arithmetic(self):
        inputs = synthetic_inputs()
        result = evaluate_links(inputs)
        self.assertIs(result.original_inputs, inputs)
        self.assertEqual(result.diagnostics.quantities, evaluate(inputs).quantities)
        self.assertEqual(len(result.checks), 10)
        self.assertTrue(all(check.status == 'MATCHED_DECLARATIONS'
                            for check in result.checks))
        self.assertIs(result.diagnostics.scientific_acceptance, False)

    def test_binding_missing_parameters_only_blocks_household_foc(self):
        links = tuple(link for link in synthetic_links() if link.name != 'parameter_file')
        result = evaluate_links(links=links)
        self.assertEqual(result.diagnostics['Q_C'].status, 'UNPROVEN')
        self.assertEqual(result.diagnostics['I_hh_raw'].value, 24.0)
        self.assertEqual(result.diagnostics['M'].value, 5 / 8)
        self.assertEqual(result.diagnostics['B'].value, 10.0)
        check = next(check for check in result.checks if check.name == 'parameter_file')
        self.assertIn('missing link', check.reasons)

    def test_binding_kernel_parameter_difference_preserves_household_result(self):
        result = evaluate_links(links=change_link(
            synthetic_links(), 'kernel_parameters', value=(2.0, 2.0)))
        self.assertEqual(result.diagnostics['M'].status, 'UNPROVEN')
        self.assertEqual(result.diagnostics['Q_C'].value, 4.0)
        self.assertEqual(result.diagnostics['R_C'].value, 22.0)

    def test_binding_grid_and_final_policy_have_separate_dependencies(self):
        for name, blocked in (('grid', ('Q_C', 'M')), ('final_policy', ('Q_C',))):
            with self.subTest(link=name):
                links = tuple(link for link in synthetic_links() if link.name != name)
                result = evaluate_links(links=links)
                for quantity in blocked:
                    self.assertEqual(result.diagnostics[quantity].status, 'UNPROVEN')
                self.assertEqual(result.diagnostics['B'].value, 10.0)
                self.assertEqual(result.diagnostics['I_hh_raw'].value, 24.0)
                if name == 'final_policy':
                    self.assertEqual(result.diagnostics['M'].value, 5 / 8)

    def test_binding_units_and_population_failures_remain_local(self):
        for name, blocked, computed in (
            ('income_units', 'R_raw', 'D_Q'),
            ('labor_units', 'D_Q', 'I_hh_C'),
            ('population_scale', 'I_hh_C', 'B'),
            ('outer_prices', 'B', 'Q_C'),
            ('household_inputs', 'Q_C', 'M'),
        ):
            with self.subTest(link=name):
                result = evaluate_links(links=change_link(synthetic_links(), name, state='UNBOUND'))
                self.assertEqual(result.diagnostics[blocked].status, 'UNPROVEN')
                self.assertEqual(result.diagnostics[computed].status, 'COMPUTED')

    def test_binding_unresolved_and_cross_record_declarations_block_locally(self):
        for changes in ({'origin_id': 'other-origin'}, {'record_id': 'other-record'},
                        {'source': ''}, {'source': '  '}, {'state': False},
                        {'state': 'UNPROVEN'}, {'state': 'FAILED'}, {'value': None}):
            with self.subTest(changes=changes):
                result = evaluate_links(links=change_link(synthetic_links(), 'parameter_file', **changes))
                self.assertEqual(result.diagnostics['Q_C'].status, 'UNPROVEN')
                self.assertEqual(result.diagnostics['M'].value, 5 / 8)
                check = next(check for check in result.checks if check.name == 'parameter_file')
                self.assertTrue(check.reasons)
        links = synthetic_links()
        first = links[0]
        links = (replace(first, expected=replace(first.expected, record_id='other-record')), *links[1:])
        self.assertEqual(evaluate_links(links=links).diagnostics['Q_C'].status, 'UNPROVEN')

    def test_binding_identity_comparison_preserves_types_and_float_bits(self):
        for expected, supplied in ((True, 1), ((True,), (1,)), (1, 1.0),
                                   (0.0, -0.0), (float('nan'), float('nan')),
                                   (float('inf'), float('inf')), ((), ()),
                                   ('', ''), ('  ', '  '), ((None,), (None,)),
                                   ((('pin', ''),), (('pin', ''),))):
            with self.subTest(expected=expected, supplied=supplied):
                links = synthetic_links()
                first = replace(links[0], expected=replace(links[0].expected, value=expected),
                                supplied=replace(links[0].supplied, value=supplied))
                result = evaluate_links(links=(first, *links[1:]))
                self.assertEqual(result.diagnostics['Q_C'].status, 'UNPROVEN')
                self.assertEqual(result.checks[0].status, 'UNPROVEN')

    def test_binding_matching_metadata_keeps_original_unresolved_states(self):
        for inputs in (change_declaration(synthetic_inputs(), 'final_c', state='UNBOUND'),
                       synthetic_inputs(foc_contract=False), omit(synthetic_inputs(), 'gamma_H')):
            with self.subTest(inputs=inputs):
                result = evaluate_links(inputs)
                self.assertTrue(all(check.status == 'MATCHED_DECLARATIONS'
                                    for check in result.checks))
                self.assertEqual(result.diagnostics['Q_C'].status, 'UNPROVEN')

    def test_binding_empty_links_keep_raw_Q_and_all_original_values(self):
        inputs = synthetic_inputs()
        result = evaluate_links(inputs, links=())
        self.assertEqual(result.diagnostics['Q_raw'].value, 3.0)
        self.assertEqual(result.diagnostics['Q_C'].status, 'UNPROVEN')
        self.assertEqual(len(result.checks), 10)
        self.assertEqual(dict(result.diagnostics.declared_inputs.declarations)['C'].value, (1.0, 2.0))
        self.assertIs(result.original_inputs, inputs)

    def test_binding_nonunit_curvatures_and_distinct_price_versions_handcheck(self):
        inputs = synthetic_inputs(C=(1.0, 4.0), g=(1 / 3, 2 / 3), Z=(1.0, 4.0),
            W_in=9.0, W=16.0, H=3.0, p=0.4, phi_H=2.0, nu_K=2.0,
            alpha_l=0.5, q_raw=4.0, v=(2.0, 5.0), L_A1=(3.0, 1.0))
        links = synthetic_links()
        values = {'household_inputs': ('hh-price-v1', 9.0, 1.0),
                  'kernel_parameters': (2.0, 2.0),
                  'outer_prices': ('outer-price-v2', 16.0),
                  'population_scale': (3.0, 0.4, 'synthetic-scale')}
        links = tuple(replace(link, expected=replace(link.expected, value=values[link.name]),
                              supplied=replace(link.supplied, value=values[link.name]))
                      if link.name in values else link for link in links)
        result = evaluate_links(inputs, links=links).diagnostics
        expected = {'Q_raw': 4.0, 'Q_C': 5.0, 'M': 0.5, 'B': 11.0, 't_H': 0.4,
                    'T_prov': 1.2, 'D_Q': 1.0, 'I_hh_raw': 108.0,
                    'I_hh_C': 135.0, 'R_raw': 97.0, 'R_C': 124.0,
                    'Delta_index_labor': 3.6, 'R_index': -8.2}
        for name, value in expected.items():
            with self.subTest(quantity=name):
                self.assertEqual(result[name].status, 'COMPUTED')
                self.assertAlmostEqual(result[name].value, value)
        self.assertNotEqual(result['R_raw'].value,
                            3 * 16 * result['Delta_index_labor'].value)

    def test_binding_rejects_unknown_duplicate_mutable_or_malformed_links(self):
        links = synthetic_links()
        for malformed in (list(links), (replace(links[0], name='unknown'),),
                          (links[0], links[0]), (object(),),
                          (replace(links[0], supplied=None),),
                          change_link(links, 'parameter_file', value=[]),
                          change_link(links, 'parameter_file', origin_id=1)):
            with self.subTest(links=malformed), self.assertRaises(ValueError):
                evaluate_links(links=malformed)
        with self.assertRaises(ValueError):
            evaluate_links(replace(synthetic_inputs(), case_kind='actual'))

    def test_binding_preserves_original_objects_and_immutable_results(self):
        inputs, links = synthetic_inputs(), synthetic_links()
        before = repr((inputs, links))
        result = evaluate_links(inputs, links)
        self.assertIs(result.original_inputs, inputs)
        self.assertIs(result.links, links)
        self.assertEqual(repr((inputs, links)), before)
        with self.assertRaises(FrozenInstanceError):
            result.checks = ()
        with self.assertRaises(FrozenInstanceError):
            result.checks[0].status = 'PROVEN'
        failed = evaluate_links(inputs, change_link(links, 'parameter_file', value='other'))
        self.assertEqual(dict(failed.original_inputs.declarations)['gamma_H'].state, 'PROVEN')
        self.assertEqual(dict(failed.diagnostics.declared_inputs.declarations)['gamma_H'].state, 'UNPROVEN')

    def test_nonunit_H_and_independent_hand_calculations(self):
        # Cell labor is (4, 2), so the effective-labor integral is 4.
        # The consumption moment is (1 + 1/4)/2 = 5/8.
        result = evaluate(synthetic_inputs())
        expected = {
            'Q_raw': 3.0, 'Q_C': 4.0, 'M': 5 / 8, 'B': 10.0,
            't_H': 1.25, 'T_prov': 2.5, 'D_Q': 1.0,
            'I_hh_raw': 24.0, 'I_hh_C': 32.0, 'R_raw': 14.0, 'R_C': 22.0,
            'Delta_index_labor': 1.75, 'R_index': 0.0,
        }
        for name, value in expected.items():
            with self.subTest(quantity=name):
                self.assertEqual(result[name].status, 'COMPUTED')
                self.assertEqual(result[name].value, value)
                self.assertTrue(result[name].sources)
        self.assertEqual(result['B'].value, 2 * 4 * result['t_H'].value)
        self.assertNotEqual(result['B'].value, 4 * result['t_H'].value)
        self.assertEqual(result['R_raw'].value, 2 * 4 * result['Delta_index_labor'].value)

    def test_asymmetric_3d_coordinates_keep_each_C_g_Z_cell_together(self):
        consumption = (
            ((111.0, 112.0), (121.0, 122.0), (131.0, 132.0)),
            ((211.0, 212.0), (221.0, 222.0), (231.0, 232.0)),
        )
        density = (
            ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0)),
            ((7.0, 8.0), (9.0, 10.0), (11.0, 12.0)),
        )
        before = repr((consumption, density))
        cells = COMPONENT.prepare_declared_cell_tuples(
            consumption=consumption, density=density, z=(2.0, 5.0),
            axis_order=('b', 'a', 'z'), case_kind='synthetic',
        )
        self.assertEqual(cells.shape, (2, 3, 2))
        self.assertEqual(cells.axis_order, ('b', 'a', 'z'))
        self.assertEqual(cells.linearization, 'C')
        self.assertEqual(cells.consumption, (111, 112, 121, 122, 131, 132,
                                           211, 212, 221, 222, 231, 232))
        self.assertEqual(cells.density, tuple(range(1, 13)))
        self.assertEqual(cells.ability, (2.0, 5.0) * 6)
        self.assertEqual(repr((consumption, density)), before)
        with self.assertRaises(FrozenInstanceError):
            cells.shape = (3, 2, 2)

    def test_3d_mapping_reaches_the_existing_diagnostic_entry(self):
        consumption = (((1.0, 2.0),) * 3,) * 2
        density = (
            ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0)),
            ((7.0, 8.0), (9.0, 10.0), (11.0, 12.0)),
        )
        cells = COMPONENT.prepare_declared_cell_tuples(
            consumption=consumption, density=density, z=(1.0, 2.0),
            axis_order=('b', 'a', 'z'), case_kind='synthetic',
        )
        result = evaluate(synthetic_inputs(
            C=cells.consumption, g=cells.density, Z=cells.ability,
            cell_weight=1 / 78, cell_shape=cells.shape,
            axis_order=cells.axis_order, linearization=cells.linearization,
        ))
        # Odd cell weights sum to 36 and even weights sum to 42.
        self.assertAlmostEqual(result['M'].value, (36 + 42 / 4) / 78)
        self.assertAlmostEqual(result['Q_C'].value, 4.0)
        metadata = dict(result.declared_inputs.declarations)
        self.assertEqual(metadata['cell_shape'].value, (2, 3, 2))

    def test_3d_mapping_checks_rectangularity_and_Z_length(self):
        base = dict(consumption=(((1.0, 2.0),),), density=(((0.5, 0.5),),),
                    z=(1.0, 2.0), axis_order=('b', 'a', 'z'), case_kind='synthetic')
        for changes in (
            {'consumption': ()}, {'consumption': (((),),)},
            {'consumption': (((1.0, 2.0),), ((3.0,),))},
            {'density': (((0.5,),),)}, {'z': (1.0,)},
            {'consumption': (((float('nan'), 2.0),),)},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                COMPONENT.prepare_declared_cell_tuples(**(base | changes))

    def test_3d_mapping_requires_explicit_axes_and_immutable_synthetic_data(self):
        base = dict(consumption=(((1.0, 2.0),),), density=(((0.5, 0.5),),),
                    z=(1.0, 2.0), axis_order=('b', 'a', 'z'), case_kind='synthetic')
        for changes in (
            {'axis_order': ('a', 'b', 'z')}, {'axis_order': ('b', 'a')},
            {'axis_order': ['b', 'a', 'z']}, {'case_kind': 'actual'},
            {'consumption': [[[1.0, 2.0]]]}, {'z': [1.0, 2.0]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                COMPONENT.prepare_declared_cell_tuples(**(base | changes))

    def test_3d_mapping_retains_domain_values_for_local_diagnostics(self):
        cells = COMPONENT.prepare_declared_cell_tuples(
            consumption=(((0.0, 2.0),),), density=(((-0.5, 1.5),),),
            z=(1.0, 2.0), axis_order=('b', 'a', 'z'), case_kind='synthetic',
        )
        self.assertEqual(cells.consumption, (0.0, 2.0))
        self.assertEqual(cells.density, (-0.5, 1.5))
        result = evaluate(synthetic_inputs(C=cells.consumption, g=cells.density, Z=cells.ability))
        self.assertEqual(result['M'].status, 'DOMAIN_INVALID')
        self.assertEqual(result['Q_C'].status, 'DOMAIN_INVALID')
        self.assertEqual(result['B'].value, 10.0)

    def test_3d_mapping_leaves_evidence_declarations_to_the_caller(self):
        cells = COMPONENT.prepare_declared_cell_tuples(
            consumption=(((1.0, 2.0),),), density=(((0.5, 0.5),),),
            z=(1.0, 2.0), axis_order=('b', 'a', 'z'), case_kind='synthetic',
        )
        result = evaluate(synthetic_inputs(
            C=cells.consumption, g=cells.density, Z=cells.ability,
            cell_alignment=False,
        ))
        self.assertEqual(result['Q_C'].status, 'UNPROVEN')
        self.assertEqual(result['M'].status, 'UNPROVEN')
        self.assertEqual(result['I_hh_raw'].value, 24.0)

    def test_all_unresolved_state_forms_block_the_dependent_quantity(self):
        for state in ('UNPROVEN', 'UNBOUND', 'FAILED', False, True, None):
            with self.subTest(state=state):
                inputs = change_declaration(synthetic_inputs(), 'final_c', state=state)
                result = evaluate(inputs)
                for name in ('Q_C', 'D_Q', 'I_hh_C', 'R_C'):
                    self.assertEqual(result[name].status, 'UNPROVEN')
                    self.assertIsNone(result[name].value)
                self.assertEqual(result['I_hh_raw'].value, 24.0)
                self.assertEqual(result['M'].value, 5 / 8)

    def test_false_contract_and_missing_values_are_unresolved(self):
        for inputs in (
            synthetic_inputs(final_c=False),
            synthetic_inputs(alphac_H=None),
            omit(synthetic_inputs(), 'final_c'),
        ):
            with self.subTest(inputs=inputs):
                result = evaluate(inputs)
                self.assertEqual(result['Q_C'].status, 'UNPROVEN')
                self.assertEqual(result['B'].value, 10.0)

    def test_input_labor_weight_does_not_supply_a_missing_foc_coefficient(self):
        result = evaluate(omit(synthetic_inputs(input_labor_weight=1.0), 'alphal_H'))
        self.assertEqual(result['Q_C'].status, 'UNPROVEN')
        self.assertIn('alphal_H/missing declaration', result['Q_C'].reasons)
        self.assertEqual(result['R_raw'].value, 14.0)

    def test_missing_B_propagates_to_both_bill_differences(self):
        result = evaluate(omit(synthetic_inputs(), 'v'))
        for name in ('B', 'R_raw', 'R_C', 'R_index'):
            self.assertEqual(result[name].status, 'UNPROVEN')
            self.assertIsNone(result[name].value)
        self.assertEqual(result['Q_C'].value, 4.0)
        self.assertEqual(result['I_hh_raw'].value, 24.0)
        self.assertEqual(result['D_Q'].value, 1.0)

    def test_missing_H_blocks_total_income_but_keeps_labor_and_payroll(self):
        result = evaluate(omit(synthetic_inputs(), 'H'))
        for name in ('T_prov', 'I_hh_raw', 'I_hh_C', 'R_raw', 'R_C', 'R_index'):
            self.assertEqual(result[name].status, 'UNPROVEN')
        self.assertEqual(result['B'].value, 10.0)
        self.assertEqual(result['Q_C'].value, 4.0)

    def test_raw_scale_contract_is_local_to_raw_labor_comparisons(self):
        result = evaluate(synthetic_inputs(q_raw_contract=False))
        self.assertEqual(result['Q_raw'].value, 3.0)
        for name in ('D_Q', 'I_hh_raw', 'R_raw', 'Delta_index_labor'):
            self.assertEqual(result[name].status, 'UNPROVEN')
        self.assertEqual(result['I_hh_C'].value, 32.0)

    def test_household_parameters_are_independent_of_kernel_parameters(self):
        result = evaluate(synthetic_inputs(gamma_H=1.0))
        self.assertEqual(result['Q_C'].value, 6.0)
        self.assertEqual(result['M'].value, 5 / 8)
        self.assertEqual(result['t_H'].value, 1.25)

    def test_nonunit_kernel_curvature_has_both_inverse_exponents(self):
        result = evaluate(synthetic_inputs(C=(1.0, 4.0), gamma_K=2.0, nu_K=2.0))
        # M = (1 + 1/4)/2 and sqrt(W) = 2, giving t_H = (1/2)*(5/8)*2.
        self.assertEqual(result['M'].value, 5 / 8)
        self.assertEqual(result['t_H'].value, 5 / 8)
        self.assertEqual(result['T_prov'].value, 1.25)
        self.assertEqual(result['R_index'].value, 5.0)

    def test_foc_coefficient_power_and_consumption_weight(self):
        base = synthetic_inputs(Z=(1.0, 4.0), phi_H=2.0)
        # Both cell labor values are 2. The integral is (2 + 8)/2 = 5.
        self.assertEqual(evaluate(base)['Q_C'].value, 5.0)
        self.assertEqual(evaluate(change_declaration(base, 'alphal_H', value=4.0))['Q_C'].value, 2.5)
        self.assertEqual(evaluate(change_declaration(base, 'alphac_H', value=4.0))['Q_C'].value, 10.0)

    def test_cellwise_consumption_is_separate_from_density(self):
        result = evaluate(synthetic_inputs())
        self.assertEqual(result['M'].value, 5 / 8)
        self.assertNotEqual(result['M'].value, (1.5) ** -2)
        self.assertNotEqual(result['M'].value, 2.5)  # Power applied to C*g.
        self.assertEqual(evaluate(synthetic_inputs(g=(1.0, 1.0)))['M'].value, 1.25)
        self.assertEqual(evaluate(synthetic_inputs(g=(1.0, 1.0)))['Q_C'].value, 8.0)

    def test_Z_changes_household_labor_without_entering_the_outer_moment(self):
        result = evaluate(synthetic_inputs(Z=(1.0, 4.0)))
        self.assertEqual(result['Q_C'].value, 10.0)
        self.assertEqual(result['M'].value, 5 / 8)
        self.assertEqual(result['B'].value, 10.0)

    def test_A1_payroll_receives_no_extra_H_or_p(self):
        result = evaluate(synthetic_inputs(H=3.0, p=0.25))
        self.assertEqual(result['B'].value, 10.0)
        self.assertEqual(result['R_index'].value, 2.5)

    def test_entering_and_outer_wages_keep_distinct_income_results(self):
        result = evaluate(synthetic_inputs(W_in=3.0))
        self.assertEqual(result['R_raw'].value, 8.0)
        self.assertNotEqual(result['R_raw'].value, 2 * 4 * result['Delta_index_labor'].value)

    def test_record_origin_and_source_mismatches_are_local(self):
        for changes in ({'record_id': 'other'}, {'origin_id': 'other'}, {'source': ''}):
            with self.subTest(changes=changes):
                result = evaluate(change_declaration(synthetic_inputs(), 'C', **changes))
                self.assertEqual(result['Q_C'].status, 'UNPROVEN')
                self.assertEqual(result['M'].status, 'UNPROVEN')
                self.assertEqual(result['B'].value, 10.0)
                self.assertEqual(result['I_hh_raw'].value, 24.0)

    def test_invalid_domains_propagate_without_altering_other_quantities(self):
        for changes in ({'C': (0.0, 2.0)}, {'g': (-0.5, 0.5)}, {'cell_weight': 0.0},
                        {'C': (float('nan'), 2.0)}, {'nu_K': 0.0}):
            with self.subTest(changes=changes):
                result = evaluate(synthetic_inputs(**changes))
                self.assertEqual(result['M'].status, 'DOMAIN_INVALID')
                self.assertEqual(result['t_H'].status, 'UNPROVEN')
                self.assertEqual(result['B'].value, 10.0)
                self.assertEqual(result['I_hh_raw'].value, 24.0)

    def test_boolean_numeric_parameter_is_rejected(self):
        result = evaluate(synthetic_inputs(alphac_H=True))
        self.assertEqual(result['Q_C'].status, 'DOMAIN_INVALID')
        self.assertEqual(result['M'].value, 5 / 8)

    def test_alignment_and_payroll_lengths_are_checked_independently(self):
        result = evaluate(synthetic_inputs(Z=(1.0,)))
        self.assertEqual(result['Q_C'].status, 'DOMAIN_INVALID')
        self.assertEqual(result['M'].value, 5 / 8)
        result = evaluate(synthetic_inputs(L_A1=(1.0,)))
        self.assertEqual(result['B'].status, 'DOMAIN_INVALID')
        self.assertEqual(result['R_C'].status, 'UNPROVEN')
        self.assertEqual(result['Q_C'].value, 4.0)

    def test_zero_H_p_and_wages_require_no_inverse_division(self):
        result = evaluate(synthetic_inputs(H=0.0, p=0.0, W=0.0, W_in=0.0))
        for name in ('Q_C', 't_H', 'T_prov', 'I_hh_raw', 'I_hh_C'):
            self.assertEqual(result[name].value, 0.0)
        self.assertEqual(result['R_raw'].value, -10.0)

    def test_inputs_outputs_and_qualification_flags(self):
        inputs = synthetic_inputs()
        before = repr(inputs)
        result = evaluate(inputs)
        self.assertEqual(repr(inputs), before)
        self.assertIs(result.declared_inputs, inputs)
        self.assertEqual(result['Q_raw'].value, 3.0)
        with self.assertRaises(FrozenInstanceError):
            result['Q_C'].value = 0.0
        with self.assertRaises(FrozenInstanceError):
            inputs.declarations = ()
        for name in ('runtime_admitted', 'consumer_ready', 'scientific_acceptance',
                     'formal_ha_accepted', 'model_activation', 'Results', 'REAL_GE'):
            self.assertIs(getattr(result, name), False)
        self.assertEqual(result['R_raw'].unit, 'provincial_income')
        self.assertEqual(result['Delta_index_labor'].unit, 'per_H_labor')

    def test_explicit_synthetic_scope_and_immutable_input_schema(self):
        with self.assertRaises(ValueError):
            evaluate(replace(synthetic_inputs(), case_kind='actual'))
        with self.assertRaises(ValueError):
            evaluate(synthetic_inputs(C=[1.0, 2.0]))
        with self.assertRaises(ValueError):
            evaluate(replace(synthetic_inputs(), labor_unit_id=''))
        with self.assertRaises(ValueError):
            evaluate(replace(synthetic_inputs(), case_kind=True))
        with self.assertRaises(ValueError):
            evaluate(change_declaration(synthetic_inputs(), 'C', state=[]))
        with self.assertRaises(ValueError):
            evaluate(change_declaration(synthetic_inputs(), 'C', origin_id=1))
        inputs = synthetic_inputs()
        with self.assertRaises(ValueError):
            evaluate(replace(inputs, declarations=inputs.declarations + inputs.declarations[:1]))

    def test_module_imports_and_process_calls_stay_in_the_authorized_files(self):
        tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
        modules = set()
        forbidden_calls = {'open', 'exec', 'eval', 'compile', '__import__'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            if isinstance(node, ast.ImportFrom):
                modules.add(node.module)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, forbidden_calls)
        self.assertEqual(modules, {'dataclasses', 'math'})
        self.assertEqual(IMPORTED_MODEL_MODULES, set())
        allowed = {str(SOURCE).replace('\\', '/').lower(), str(Path(__file__)).replace('\\', '/').lower()}
        self.assertTrue(PROJECT_CALLS <= allowed, PROJECT_CALLS - allowed)

    def test_collection_import_preserves_the_callers_profiler(self):
        name = '_final_c_collection_probe'
        previous_profile = sys.getprofile()
        previous_component = sys.modules[SPEC.name]
        probe_spec = importlib.util.spec_from_file_location(name, __file__)
        probe = importlib.util.module_from_spec(probe_spec)
        sys.modules[name] = probe
        try:
            probe_spec.loader.exec_module(probe)
            self.assertIs(sys.getprofile(), previous_profile)
            self.assertEqual(probe.IMPORTED_MODEL_MODULES, set())
        finally:
            sys.modules.pop(name, None)
            sys.modules[SPEC.name] = previous_component


def run_isolated_checks():
    previous_profile = sys.getprofile()
    PROJECT_CALLS.clear()
    sys.setprofile(record_project_calls)
    try:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(FinalCDiagnosticTests)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        sys.setprofile(previous_profile)
    allowed = {str(SOURCE).replace('\\', '/').lower(), str(Path(__file__)).replace('\\', '/').lower()}
    unexpected = PROJECT_CALLS - allowed
    print('Project files observed by call profiler', sorted(PROJECT_CALLS))
    if unexpected:
        print('Unexpected project files', sorted(unexpected))
    return 0 if result.wasSuccessful() and not unexpected else 1


if __name__ == '__main__':
    sys.exit(run_isolated_checks())
