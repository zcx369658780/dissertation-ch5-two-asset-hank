"""Synthetic companion records, loaded without the scientific package."""

import ast
from dataclasses import FrozenInstanceError, replace
import importlib.util
from pathlib import Path
import sys
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/ch5_two_asset_hank/multi_province/outer_final_c_record_adapter.py'
BASE_TEST = Path(__file__).with_name('test_outer_final_c_diagnostics.py')
MODEL_MODULES_BEFORE_LOAD = {name for name in sys.modules if name.startswith('ch5_two_asset_hank')}
SPEC = importlib.util.spec_from_file_location('_final_c_record_fixture', BASE_TEST)
BASE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = BASE
SPEC.loader.exec_module(BASE)
COMPONENT = BASE.COMPONENT
NAMESPACE = '_synthetic_final_c_record_package'
PACKAGE = types.ModuleType(NAMESPACE)
PACKAGE.__path__ = []
sys.modules[NAMESPACE] = PACKAGE
sys.modules[NAMESPACE + '.outer_final_c_diagnostics'] = COMPONENT
ADAPTER_SPEC = importlib.util.spec_from_file_location(NAMESPACE + '.outer_final_c_record_adapter', SOURCE)
ADAPTER = importlib.util.module_from_spec(ADAPTER_SPEC)
sys.modules[ADAPTER_SPEC.name] = ADAPTER
ADAPTER_SPEC.loader.exec_module(ADAPTER)
IMPORTED_MODEL_MODULES = {
    name for name in sys.modules if name.startswith('ch5_two_asset_hank')
} - MODEL_MODULES_BEFORE_LOAD


FIELDS = {
    'kernel_parameters': ('gamma_K', 'nu_K'),
    'household_inputs': ('W_in', 'alphal_H'),
    'outer_prices': ('W', 'alpha_l', 'v', 'L_A1'),
}


def records_for(inputs):
    declarations = dict(inputs.declarations)
    records = tuple(ADAPTER.SyntheticCompanionRecord(
        role, 2, 'synthetic-producer-' + role,
        tuple((name, replace(declarations[name], source='synthetic producer ' + name))
              for name in fields),
    ) for role, fields in FIELDS.items())
    next_value = COMPONENT.DeclaredValue(
        99.0, 'PROVEN', inputs.origin_id, inputs.record_id, 'synthetic next wage producer')
    return (*records, ADAPTER.SyntheticCompanionRecord(
        'next_wage', 3, 'synthetic-next-producer', (('W_next', next_value),)))


def other_links():
    return tuple(link for link in BASE.synthetic_links() if link.name not in FIELDS)


def edit_record(records, selected_role, **changes):
    return tuple(replace(record, **changes) if record.role == selected_role else record
                 for record in records)


def edit_field(records, role, name, **changes):
    record = next(record for record in records if record.role == role)
    fields = tuple((key, replace(value, **changes) if key == name else value)
                   for key, value in record.declarations)
    return edit_record(records, role, declarations=fields)


def evaluate(inputs=None, records=None, links=None, iteration=2):
    inputs = BASE.synthetic_inputs() if inputs is None else inputs
    return ADAPTER.evaluate_synthetic_final_c_records(
        inputs, entering_iteration=iteration,
        records=records_for(inputs) if records is None else records,
        links=other_links() if links is None else links,
    )


class FinalCRecordAdapterTests(unittest.TestCase):
    def test_complete_records_reuse_all_original_arithmetic(self):
        inputs = BASE.synthetic_inputs()
        records = records_for(inputs)
        result = evaluate(inputs, records)
        self.assertIs(result.records, records)
        self.assertIs(result.binding.original_inputs, inputs)
        self.assertEqual(result.binding.diagnostics.quantities, BASE.evaluate(inputs).quantities)
        self.assertTrue(all(check.status == 'MATCHED_DECLARATIONS'
                            for check in result.record_checks[:3]))
        self.assertEqual(result.record_checks[3].status, 'DECLARED_FOR_NEXT_ITERATION')

    def test_kernel_numeric_mismatch_blocks_moment_preserves_household(self):
        inputs = BASE.synthetic_inputs()
        records = edit_field(records_for(inputs), 'kernel_parameters', 'gamma_K', value=3.0)
        result = evaluate(inputs, records).binding.diagnostics
        self.assertEqual(result['M'].status, 'UNPROVEN')
        self.assertEqual(result['Q_C'].value, 4.0)
        self.assertEqual(result['Q_raw'].value, 3.0)

    def test_missing_kernel_record_has_local_dependencies(self):
        records = tuple(record for record in records_for(BASE.synthetic_inputs())
                        if record.role != 'kernel_parameters')
        result = evaluate(records=records)
        self.assertEqual(result.binding.diagnostics['M'].status, 'UNPROVEN')
        self.assertEqual(result.binding.diagnostics['I_hh_raw'].value, 24.0)
        self.assertIn('missing companion record', result.record_checks[0].reasons)

    def test_partial_kernel_record_preserves_missing_field_reason(self):
        records = records_for(BASE.synthetic_inputs())
        kernel = records[0]
        records = edit_record(records, 'kernel_parameters', declarations=kernel.declarations[:1])
        result = evaluate(records=records)
        self.assertIn('nu_K/missing declaration', result.record_checks[0].reasons)
        self.assertEqual(result.binding.diagnostics['Q_C'].value, 4.0)

    def test_allocation_price_values_are_bound_independently(self):
        inputs = BASE.synthetic_inputs()
        for name, value in (('W', 5.0), ('alpha_l', 2.0), ('v', (3.0, 4.0)),
                            ('L_A1', (1.0, 3.0))):
            with self.subTest(name=name):
                records = edit_field(records_for(inputs), 'outer_prices', name, value=value)
                result = evaluate(inputs, records).binding.diagnostics
                self.assertEqual(result['B'].status, 'UNPROVEN')
                self.assertEqual(result['t_H'].status, 'UNPROVEN')
                self.assertEqual(result['Q_C'].value, 4.0)

    def test_distinct_entering_and_allocation_wages_are_retained(self):
        inputs = BASE.synthetic_inputs(W_in=9.0, W=16.0)
        result = evaluate(inputs)
        self.assertEqual(result.binding.diagnostics.quantities, BASE.evaluate(inputs).quantities)
        self.assertEqual(dict(result.records[1].declarations)['W_in'].value, 9.0)
        self.assertEqual(dict(result.records[2].declarations)['W'].value, 16.0)
        self.assertEqual(dict(result.records[3].declarations)['W_next'].value, 99.0)

    def test_next_wage_changes_never_reprice_current_quantities(self):
        records = records_for(BASE.synthetic_inputs())
        first = evaluate(records=records)
        changed = edit_field(records, 'next_wage', 'W_next', value=12345.0)
        second = evaluate(records=changed)
        self.assertEqual(first.binding.diagnostics.quantities, second.binding.diagnostics.quantities)
        self.assertEqual(dict(second.records[-1].declarations)['W_next'].value, 12345.0)

    def test_next_record_cannot_fill_a_missing_current_wage(self):
        records = tuple(record for record in records_for(BASE.synthetic_inputs())
                        if record.role != 'household_inputs')
        result = evaluate(records=records).binding.diagnostics
        self.assertEqual(result['Q_C'].status, 'UNPROVEN')
        self.assertEqual(result['I_hh_raw'].status, 'UNPROVEN')
        self.assertEqual(result['M'].value, 0.625)

    def test_wrong_current_iteration_blocks_only_its_group(self):
        records = edit_record(records_for(BASE.synthetic_inputs()), 'kernel_parameters', entering_iteration=3)
        result = evaluate(records=records)
        self.assertIn('entering iteration mismatch', result.record_checks[0].reasons)
        self.assertEqual(result.binding.diagnostics['M'].status, 'UNPROVEN')
        self.assertEqual(result.binding.diagnostics['Q_C'].value, 4.0)

    def test_wrong_next_iteration_is_reported_without_blocking_current(self):
        records = records_for(BASE.synthetic_inputs())
        changed = edit_record(records, 'next_wage', entering_iteration=2)
        result = evaluate(records=changed)
        self.assertEqual(result.record_checks[-1].status, 'UNPROVEN')
        self.assertIn('entering iteration mismatch', result.record_checks[-1].reasons)
        self.assertEqual(result.binding.diagnostics.quantities,
                         evaluate(records=records).binding.diagnostics.quantities)

    def test_report_retains_target_iteration_without_companion_records(self):
        first = evaluate(records=(), iteration=2)
        second = evaluate(records=(), iteration=3)
        self.assertEqual(first.entering_iteration, 2)
        self.assertEqual(second.entering_iteration, 3)
        self.assertNotEqual(first, second)
        self.assertEqual(first.binding.diagnostics['Q_raw'].value, 3.0)

    def test_missing_or_invalid_next_wage_stays_local(self):
        records = records_for(BASE.synthetic_inputs())
        cases = [records[:-1]]
        for value in (None, True, float('nan'), float('inf'), -1.0):
            cases.append(edit_field(records, 'next_wage', 'W_next', value=value))
        expected = evaluate(records=records).binding.diagnostics.quantities
        for changed in cases:
            with self.subTest(records=changed):
                result = evaluate(records=changed)
                self.assertEqual(result.record_checks[-1].status, 'UNPROVEN')
                self.assertEqual(result.binding.diagnostics.quantities, expected)

    def test_unresolved_cross_record_and_source_fields_are_retained(self):
        inputs = BASE.synthetic_inputs()
        for changes in ({'state': 'UNPROVEN'}, {'value': None}, {'origin_id': 'other'},
                        {'record_id': 'other'}, {'source': '  '}):
            with self.subTest(changes=changes):
                records = edit_field(records_for(inputs), 'household_inputs', 'W_in', **changes)
                result = evaluate(inputs, records)
                self.assertTrue(result.record_checks[1].reasons)
                self.assertEqual(result.binding.diagnostics['Q_C'].status, 'UNPROVEN')
                self.assertEqual(result.binding.diagnostics['B'].value, 10.0)

    def test_original_declaration_state_is_never_upgraded(self):
        inputs = BASE.synthetic_inputs()
        records = records_for(inputs)
        unresolved = BASE.change_declaration(inputs, 'gamma_K', state='UNPROVEN')
        result = evaluate(unresolved, records)
        self.assertEqual(result.binding.diagnostics['M'].status, 'UNPROVEN')
        self.assertEqual(dict(result.binding.original_inputs.declarations)['gamma_K'].state, 'UNPROVEN')

    def test_exact_types_and_float_bits_are_compared(self):
        for value in (2, 2.0000000000000004):
            with self.subTest(value=value):
                records = edit_field(records_for(BASE.synthetic_inputs()), 'kernel_parameters', 'gamma_K', value=value)
                self.assertEqual(evaluate(records=records).binding.diagnostics['M'].status, 'UNPROVEN')

    def test_blank_producer_id_remains_an_unproven_record(self):
        records = edit_record(records_for(BASE.synthetic_inputs()), 'kernel_parameters', producer_record_id=' ')
        result = evaluate(records=records)
        self.assertIn('producer record unresolved', result.record_checks[0].reasons)
        self.assertEqual(result.binding.diagnostics['M'].status, 'UNPROVEN')

    def test_remaining_seven_links_keep_their_existing_dependencies(self):
        links = tuple(link for link in other_links() if link.name != 'parameter_file')
        result = evaluate(links=links).binding.diagnostics
        self.assertEqual(result['Q_C'].status, 'UNPROVEN')
        self.assertEqual(result['M'].value, 0.625)
        self.assertEqual(result['B'].value, 10.0)

    def test_missing_expected_fields_cannot_be_completed_by_producer(self):
        inputs = BASE.synthetic_inputs()
        records = records_for(inputs)
        result = evaluate(BASE.omit(inputs, 'gamma_K'), records)
        self.assertIn('expected/gamma_K/missing declaration', result.record_checks[0].reasons)
        self.assertEqual(result.binding.diagnostics['M'].status, 'UNPROVEN')
        self.assertEqual(result.binding.diagnostics['Q_C'].value, 4.0)

    def test_invalid_link_names_raise_the_existing_value_error(self):
        links = other_links()
        for name in ([], {}, None, True):
            with self.subTest(name=name), self.assertRaises(ValueError):
                evaluate(links=(replace(links[0], name=name), *links[1:]))

    def test_synthetic_case_and_immutable_collections_are_required(self):
        inputs = BASE.synthetic_inputs()
        for case_kind in ('real', None, True):
            with self.subTest(case_kind=case_kind), self.assertRaises(ValueError):
                evaluate(replace(inputs, case_kind=case_kind))
        with self.assertRaises(ValueError):
            evaluate(records=list(records_for(inputs)))
        with self.assertRaises(ValueError):
            evaluate(links=list(other_links()))
        with self.assertRaises(ValueError):
            evaluate(iteration=True)

    def test_unknown_duplicate_and_reserved_names_are_rejected(self):
        records = records_for(BASE.synthetic_inputs())
        for changed in ((*records, records[0]), edit_record(records, 'kernel_parameters', role='other')):
            with self.subTest(records=changed), self.assertRaises(ValueError):
                evaluate(records=changed)
        with self.assertRaises(ValueError):
            evaluate(links=BASE.synthetic_links())
        kernel = records[0]
        for declarations in (list(kernel.declarations), (*kernel.declarations, kernel.declarations[0]),
                             (('unknown', kernel.declarations[0][1]),),
                             (('gamma_K', replace(kernel.declarations[0][1], value=[])),)):
            with self.subTest(declarations=declarations), self.assertRaises(ValueError):
                evaluate(records=edit_record(records, 'kernel_parameters', declarations=declarations))

    def test_records_are_frozen_and_formal_flags_stay_false(self):
        records = records_for(BASE.synthetic_inputs())
        result = evaluate(records=records)
        with self.assertRaises(FrozenInstanceError):
            records[0].entering_iteration = 8
        with self.assertRaises(FrozenInstanceError):
            result.records = ()
        for name in ('runtime_admitted', 'consumer_ready', 'scientific_acceptance',
                     'formal_ha_accepted', 'model_activation', 'Results', 'REAL_GE'):
            self.assertIs(getattr(result.binding.diagnostics, name), False)

    def test_adapter_has_only_component_and_standard_library_imports(self):
        tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
        imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertEqual(imports, {'dataclasses', 'outer_final_c_diagnostics'})
        self.assertFalse(any(isinstance(node, ast.Import) for node in ast.walk(tree)))
        self.assertEqual(IMPORTED_MODEL_MODULES, set())

    def test_loading_with_preexisting_model_namespace_preserves_import_boundary(self):
        probe_name = '_final_c_existing_namespace_probe'
        existing_name = 'ch5_two_asset_hank.synthetic_preexisting_probe'
        names = (probe_name, existing_name, SPEC.name, BASE.SPEC.name, NAMESPACE,
                 NAMESPACE + '.outer_final_c_diagnostics', ADAPTER_SPEC.name)
        previous = {name: sys.modules.get(name) for name in names}
        previous_profile = sys.getprofile()
        try:
            sys.modules[existing_name] = types.ModuleType(existing_name)
            spec = importlib.util.spec_from_file_location(probe_name, __file__)
            probe = importlib.util.module_from_spec(spec)
            sys.modules[probe_name] = probe
            spec.loader.exec_module(probe)
            probe.FinalCRecordAdapterTests(
                'test_adapter_has_only_component_and_standard_library_imports',
            ).test_adapter_has_only_component_and_standard_library_imports()
            self.assertIs(sys.getprofile(), previous_profile)
        finally:
            for name, module in previous.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module


if __name__ == '__main__':
    calls = set()
    prefix = str(ROOT).replace('\\', '/').lower() + '/'

    def record_call(frame, event, argument):
        path = frame.f_code.co_filename.replace('\\', '/').lower()
        if event == 'call' and path.startswith(prefix):
            calls.add(path)

    previous_profile = sys.getprofile()
    sys.setprofile(record_call)
    try:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(FinalCRecordAdapterTests))
    finally:
        sys.setprofile(previous_profile)
    allowed = {str(path).replace('\\', '/').lower() for path in
               (SOURCE, BASE.SOURCE, BASE_TEST, Path(__file__))}
    print('Project files observed by call profiler', sorted(calls))
    sys.exit(0 if result.wasSuccessful() and calls <= allowed else 1)
