"""Supplied one-turn data only; no O2/model factory or scientific producer loads."""
from dataclasses import FrozenInstanceError, replace
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

sys.dont_write_bytecode = True
SOURCE = Path(__file__).resolve().parents[1] / 'src/ch5_two_asset_hank/multi_province'
NAMESPACE = '_ch5_outer_one_turn_checks'


def encode(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name):
    qualified = NAMESPACE + '.' + name
    if qualified in sys.modules:
        return sys.modules[qualified]
    spec = importlib.util.spec_from_file_location(qualified, SOURCE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[qualified] = module
    spec.loader.exec_module(module)
    return module


class OuterOneTurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before = set(sys.modules)
        package = ModuleType(NAMESPACE)
        package.__path__ = [str(SOURCE)]
        sys.modules[NAMESPACE] = package
        cls.turn = load('outer_one_turn')
        cls.a1 = load('outer_a1_scale')
        cls.binding = load('temp31_binding_skeleton')
        cls.hh = load('outer_household_fiscal')
        cls.pre = load('temp31_wage_evidence_preflight')
        cls.bridge = load('outer_production_wage_bridge')
        cls.loaded_modules = set(sys.modules) - before

    @classmethod
    def tearDownClass(cls):
        for name in tuple(sys.modules):
            if name == NAMESPACE or name.startswith(NAMESPACE + '.'):
                del sys.modules[name]

    def fixture(self, count=2, extra_flags=None):
        order = ('A', 'B') if count == 2 else tuple('TOY_'+str(i) for i in range(count))
        def pattern(a, b):
            return tuple(a if i % 2 == 0 else b for i in range(count))
        h, p = pattern(4, 8), pattern(.5, .25)
        tax, old_wage, old_ra, ratio = pattern(.25, .5), pattern(1, 1.5), pattern(.1, .2), pattern(.2, .3)
        transfers, govinv = pattern(.5, 1), pattern(1, 2)
        rows = [dict(name=name, N=h[i], tau=tax[i], Tt=transfers[i], wjt=old_wage[i], ra=old_ra[i],
                     inter_prv_ratio=ratio[i], GovInv=govinv[i], Yt=9+i, Zt=2+i, pit=.02,
                     rah=.09, rb=.02, rb_gap=.07, w=19, metadata={'labels': ['KEPT']})
                for i, name in enumerate(order)]
        rows[0].update(extra_flags or {})
        raw = encode(rows)
        c = self.binding.BindingContext('TOY_TURN', order, 3, sha(raw), '2'*64, '3'*64)
        units = self.hh.HouseholdFiscalUnits('TOY_H', 'TOY_MONEY', 'TOY_PERIOD')
        ratios = tuple(self.a1.OriginEmploymentRatio(c, name, p[i], 'TOY_H', 'TOY_P_'+name)
                       for i, name in enumerate(order))
        scales = self.a1.prepare_a1_scales(c, raw, ratios, h_unit_id='TOY_H')
        values = dict(ct=pattern(1, 2), household_lt=pattern(.5, 1), at=pattern(2, 3),
                      bt=pattern(1, 2), at_tax=pattern(.25, -.5), converged=(True,)*count,
                      diagnostics=tuple(dict(scope=self.turn.O2_SCOPE, origin=name, origin_index=i,
                        iteration=3, entering_snapshot_sha256=c.snapshot_sha256,
                        scientific_execution_verified=False) for i, name in enumerate(order)))
        flags = dict(scope=self.turn.O2_SCOPE, consumer_ready=False,
                     real_execution_enabled=False, formal_ha_accepted=False)
        prepared = SimpleNamespace(context=c, entering_snapshot=raw, **flags)
        batch = SimpleNamespace(prepared=prepared, household_outputs=SimpleNamespace(**values), **flags)
        matrix = ((4, 8), (8, 4)) if count == 2 else tuple(tuple(2 for _ in order) for _ in order)
        source = self.a1.PrecomputedSourceLabor(c, h, matrix)
        adapted = self.a1.apply_a1_employment_scale(scales, source)
        phi = ((1, 2), (3, 1)) if count == 2 else tuple(tuple(1 for _ in order) for _ in order)
        sigma = ((0, .1), (.2, 0)) if count == 2 else tuple(tuple(0 for _ in order) for _ in order)
        labor = self.turn.SuppliedLaborStage(source, values['ct'], old_wage, tax, phi, sigma)
        kt, rah_next = pattern(6, 8), pattern(.3, .4)
        capital = self.turn.SuppliedCapitalStage(c, units, h, values['at'], old_ra, ratio, kt, rah_next)
        firm_wages, ra = pattern(2, 4), pattern(.5, .25)
        firms = []
        for i, name in enumerate(order):
            f = dict(Kt=kt[i]+govinv[i], Lt=adapted.labor_by_destination[i], Yt=10+i,
                     mt=.9, KNratio=2, wt0=firm_wages[i], wjt=firm_wages[i], rk=.5,
                     Thetat=0, It=1, PIt=2, Corptax=3 if i % 2 == 0 else -1,
                     ra0=ra[i], ra=ra[i], Govinc=999)
            firms.append(self.turn.SuppliedFirmStage(c, name, units, kt[i], f['Lt'], f))
        inputs = dict(gross_firm_wages=encode(firm_wages), destination_taxes=encode(tax),
                      phi_destination_origin=encode(phi), sigma_destination_origin=encode(sigma),
                      preferences=encode(dict(phi_l=5, alphal=1)), generation_snapshot=raw)
        wc = self.pre.WageInvocationContext(c.context_id, order, 3, 4, sha(raw), c.source_bundle_sha256, '4'*64)
        wage = self.make_wage(wc, inputs, encode(pattern(5, 6)))
        monetary = self.turn.SuppliedMonetaryStage(c, units.period_unit_id, .5, .25)
        return dict(household_batch=batch, scales=scales, labor=labor, capital=capital,
                    firms=tuple(firms), wage=wage, monetary=monetary, units=units)

    def make_wage(self, context, inputs, output):
        pins = tuple(self.pre.PayloadIdentity(role, sha(data), len(data)) for role, data in sorted(inputs.items()))
        envelope = self.pre.PendingWageEnvelope(context, context.source_bundle_sha256, pins, sha(output), len(output))
        record = self.bridge.adapt_production_wage_payload(envelope, output, expected_context=context)
        payloads = tuple(self.pre.WageInputPayload(role, data) for role, data in sorted(inputs.items()))
        return self.turn.SuppliedWageStage(record, payloads, 5, 1)

    def edit_wage(self, stage, changes=None, context=None):
        inputs = {p.role: p.data for p in stage.input_payloads}
        inputs.update(changes or {})
        return self.make_wage(context or stage.record.envelope.context, inputs, stage.record.output_bytes)

    def assemble(self, args):
        return self.turn.assemble_precomputed_outer_one_turn(**args)

    def test_one_turn_preserves_household_h_and_raw_fiscal_values(self):
        result = self.assemble(self.fixture())
        a, b = result.next_state
        self.assertEqual((a['N'], b['N']), (4, 8))
        self.assertEqual(result.a1_labor.scales.enterprise_e_by_origin, (2, 2))
        self.assertEqual((a['Lt_supply'], b['Lt_supply']), (4, 5))
        self.assertEqual((a['AtTax'], b['AtTax']), (.25, -.5))
        self.assertEqual((a['Tt'], b['Tt']), (.5, 1))
        self.assertEqual((a['Govinc'], b['Govinc']), (4.5, -2.5))
        self.assertEqual(result.fiscal.total_Govinc, 2)
        self.assertEqual(result.bond_interest_by_origin, (1, 4))
        self.assertEqual(result.GovSurplus, -3)

    def test_next_prices_use_supplied_stage_vintages_without_repricing(self):
        args = self.fixture()
        result = self.assemble(args)
        a, b = result.next_state
        self.assertEqual(result.next_entering_iteration, 4)
        self.assertEqual((a['w'], b['w']), (5, 6))
        self.assertEqual((a['rah'], b['rah']), (.3, .4))
        self.assertEqual((a['ra'], b['ra']), (.5, .25))
        self.assertEqual((a['Yt_1'], b['Yt_1']), (9, 10))
        self.assertEqual((a['Kt_prev'], b['Kt_prev']), (7, 10))
        self.assertEqual((a['Lt_prev'], b['Lt_prev']), (4, 5))
        self.assertEqual((a['rb'], a['it'], a['pit_1']), (.25, .5, .02))
        self.assertEqual((a['tau'], b['tau']), (.25, .5))
        self.assertIs(result.next_wage_record, args['wage'].record)

    def test_pending_wage_consumer_gate_remains_closed(self):
        result = self.assemble(self.fixture())
        with self.assertRaisesRegex(self.pre.PreflightBlocked, 'PRODUCER_INVOCATION_NOT_VERIFIED'):
            self.bridge.require_production_wage_consumer_ready(result.next_wage_record)

    def test_o2_scope_flags_snapshot_and_diagnostic_binding_are_required(self):
        changes = ('scope', 'flag', 'snapshot', 'diagnostic')
        for change in changes:
            args = self.fixture()
            batch = args['household_batch']
            if change == 'scope': batch.scope = 'WRONG'
            if change == 'flag': batch.consumer_ready = True
            if change == 'snapshot': batch.prepared.entering_snapshot += b' '
            if change == 'diagnostic': batch.household_outputs.diagnostics[0]['origin'] = 'B'
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assemble(args)

    def test_incomplete_or_invalid_household_outputs_fail(self):
        for key, value in (('ct', (1,)), ('ct', (0, 2)), ('at', (True, 3)),
                           ('household_lt', (-1, 1)), ('converged', (True, False)),
                           ('diagnostics', ())):
            args = self.fixture()
            setattr(args['household_batch'].household_outputs, key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.assemble(args)
        args = self.fixture()
        args['household_batch'] = object()
        with self.assertRaises(ValueError): self.assemble(args)

    def test_labor_input_consumption_old_wage_and_destination_tax_must_match(self):
        for key in ('consumption_input', 'entering_firm_wages_input', 'destination_taxes_input'):
            args = self.fixture()
            args['labor'] = replace(args['labor'], **{key: (9, 9)})
            with self.subTest(key=key), self.assertRaises(ValueError): self.assemble(args)

    def test_capital_uses_household_h_at_old_ra_and_entering_ratio(self):
        for key in ('household_h_input', 'household_at_input', 'entering_firm_ra_input',
                    'inter_province_ratio_input'):
            args = self.fixture()
            args['capital'] = replace(args['capital'], **{key: (2, 2)})
            with self.subTest(key=key), self.assertRaises(ValueError): self.assemble(args)

    def test_capital_context_units_and_output_vectors_are_checked(self):
        args = self.fixture()
        capital = args['capital']
        cases = (replace(capital, context=replace(capital.context, entering_iteration=2)),
                 replace(capital, units=replace(capital.units, money_unit_id='OTHER')),
                 replace(capital, kt_supply=(float('nan'), 8)),
                 replace(capital, household_rah_next=(.3,)))
        for wrong in cases:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.assemble({**args, 'capital': wrong})

    def test_firm_inputs_and_outputs_must_match_a1_labor_and_capital_supply(self):
        args = self.fixture()
        first, second = args['firms']
        cases = (replace(first, lt_supply_input=2), replace(first, kt_supply_input=2),
                 replace(first, values={**first.values, 'Lt': 2}),
                 replace(first, values={**first.values, 'Kt': 6}),
                 replace(first, values={**first.values, 'wjt': float('inf')}))
        for wrong in cases:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.assemble({**args, 'firms': (wrong, second)})

    def test_firm_axis_unit_context_fields_and_count_are_checked(self):
        args = self.fixture()
        a, b = args['firms']
        variants = ((b, a), (a,), (a, a),
                    (replace(a, context=replace(a.context, snapshot_sha256='5'*64)), b),
                    (replace(a, units=replace(a.units, period_unit_id='OTHER')), b),
                    (replace(a, values={k: v for k, v in a.values.items() if k != 'ra'}), b))
        for firms in variants:
            with self.subTest(firms=firms), self.assertRaises(ValueError):
                self.assemble({**args, 'firms': firms})

    def test_next_wage_context_timing_bundle_and_order_are_checked(self):
        args = self.fixture()
        c = args['wage'].record.envelope.context
        for change in (dict(generated_after_iteration=4, entering_iteration=5),
                       dict(source_bundle_sha256='5'*64), dict(province_order=('B', 'A')),
                       dict(context_id='OTHER')):
            wrong = self.edit_wage(args['wage'], context=replace(c, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assemble({**args, 'wage': wrong})

    def test_all_six_wage_input_roles_and_raw_pins_are_required(self):
        args = self.fixture()
        wage = args['wage']
        for inputs in (wage.input_payloads[:1], wage.input_payloads + wage.input_payloads[:1]):
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                self.assemble({**args, 'wage': replace(wage, input_payloads=inputs)})
        changed = tuple(self.pre.WageInputPayload(p.role, encode([9, 9]))
                        if p.role == 'gross_firm_wages' else p for p in wage.input_payloads)
        with self.assertRaises(ValueError):
            self.assemble({**args, 'wage': replace(wage, input_payloads=changed)})

    def test_repinned_wage_inputs_still_must_match_current_stage_values(self):
        args = self.fixture()
        changes = ({'gross_firm_wages': encode([1, 1.5])}, {'destination_taxes': encode([.5, .25])},
                   {'phi_destination_origin': encode([[1, 1], [1, 1]])},
                   {'sigma_destination_origin': encode([[0, 0], [0, 0]])},
                   {'preferences': encode(dict(phi_l=4, alphal=1))})
        for changed in changes:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.assemble({**args, 'wage': self.edit_wage(args['wage'], changed)})

    def test_generation_snapshot_cannot_be_changed_to_a_different_payload(self):
        args = self.fixture()
        with self.assertRaises(ValueError):
            self.edit_wage(args['wage'], {'generation_snapshot': b'OTHER'})

    def test_monetary_context_period_and_finite_values_are_checked(self):
        args = self.fixture()
        m = args['monetary']
        for wrong in (replace(m, context=replace(m.context, entering_iteration=2)),
                      replace(m, period_unit_id='OTHER'), replace(m, rb=float('inf')),
                      replace(m, it=True)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.assemble({**args, 'monetary': wrong})

    def test_h_unit_cannot_be_relabelled_while_reusing_scales(self):
        args = self.fixture()
        with self.assertRaises(ValueError):
            self.assemble({**args, 'units': replace(args['units'], h_unit_id='OTHER')})

    def test_entering_state_qualification_flags_cannot_leak_into_candidate_state(self):
        for key in ('consumer_ready', 'formal_ha_accepted', 'scientific_acceptance',
                    'model_activation', 'REAL_GE', 'Results'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.assemble(self.fixture(extra_flags={key: True}))
        result = self.assemble(self.fixture(extra_flags={'model_activation': False}))
        self.assertIs(result.next_state[0]['model_activation'], False)

    def test_original_positive_firm_labor_gate_is_not_relaxed_for_zero_employment(self):
        args = self.fixture()
        scales = args['scales']
        ratios = tuple(replace(row, p=0) for row in scales.employment_inputs)
        zero = self.a1.prepare_a1_scales(scales.context, scales.entering_snapshot, ratios, h_unit_id=scales.h_unit_id)
        firms = tuple(replace(f, lt_supply_input=0, values={**f.values, 'Lt': 0}) for f in args['firms'])
        with self.assertRaisesRegex(ValueError, 'FIRM_OUTPUT_SUPPLY_MISMATCH'):
            self.assemble({**args, 'scales': zero, 'firms': firms})

    def test_failure_and_success_do_not_mutate_input_stage_data(self):
        args = self.fixture()
        snapshot = args['household_batch'].prepared.entering_snapshot
        original = dict(args['firms'][0].values)
        bad = replace(args['monetary'], rb=1e308)
        with self.assertRaises(ValueError): self.assemble({**args, 'monetary': bad})
        result = self.assemble(args)
        self.assertEqual(args['firms'][0].values, original)
        self.assertEqual(args['household_batch'].prepared.entering_snapshot, snapshot)
        self.assertEqual(args['household_batch'].household_outputs.at_tax, (.25, -.5))
        self.assertEqual(result.household_values['at_tax'], (.25, -.5))

    def test_candidate_state_is_deeply_readonly_and_all_qualification_flags_stay_false(self):
        result = self.assemble(self.fixture())
        for flag in ('real_execution_enabled', 'consumer_ready', 'formal_ha_accepted',
                     'real_data_accepted', 'scientific_acceptance', 'model_activation'):
            self.assertIs(getattr(result, flag), False)
        with self.assertRaises(FrozenInstanceError): result.next_entering_iteration = 99
        with self.assertRaises(TypeError): result.next_state[0]['N'] = 99
        with self.assertRaises(TypeError): result.next_state[0]['metadata']['labels'][0] = 'CHANGED'
        with self.assertRaises(TypeError): result.household_values['ct'] = (99, 99)

    def test_31_virtual_provinces_are_precomputed_assembly_only(self):
        result = self.assemble(self.fixture(31))
        self.assertEqual(len(result.next_state), 31)
        self.assertEqual(result.fiscal.total_Govinc, 745.5)
        self.assertEqual(sum(result.bond_interest_by_origin), 76)
        self.assertEqual(result.GovSurplus, 669.5)
        self.assertIs(result.real_execution_enabled, False)

    def test_existing_o2_and_firm_field_contracts_match_without_importing_them(self):
        import ast
        tree = ast.parse((SOURCE / 'outer_ha_batch_adapter.py').read_text(encoding='utf-8'))
        scope = next(n.value.value for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'SCOPE' for t in n.targets))
        self.assertEqual(scope, self.turn.O2_SCOPE)
        batch = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'AssembledHouseholdBatch')
        self.assertTrue({'prepared', 'household_outputs', 'scope', 'consumer_ready',
                         'real_execution_enabled', 'formal_ha_accepted'} <=
                        {n.target.id for n in batch.body if isinstance(n, ast.AnnAssign)})
        firm = ast.parse((SOURCE / 'firm.py').read_text(encoding='utf-8'))
        fields = next(n for n in firm.body if isinstance(n, ast.ClassDef) and n.name == 'FirmResult')
        self.assertEqual(tuple(n.target.id for n in fields.body if isinstance(n, ast.AnnAssign)),
                         self.turn.FIRM_FIELDS)

    def test_no_scientific_producer_or_o2_factory_is_imported(self):
        import ast
        tree = ast.parse((SOURCE / 'outer_one_turn.py').read_text(encoding='utf-8'))
        modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(modules, {'__future__', 'dataclasses', 'math', 'types', 'typing',
            'outer_a1_scale', 'outer_fiscal_ledger', 'outer_household_fiscal', 'outer_payroll_tax',
            'outer_production_wage_bridge', 'temp31_binding_skeleton', 'temp31_wage_evidence_preflight'})
        self.assertFalse(any(name.startswith(('ch5_two_asset_hank', 'numpy', 'scipy')) for name in self.loaded_modules))
        self.assertFalse(any(name.endswith(('.outer_ha_batch_adapter', '.firm', '.capital_allocation',
                                            '.wage', '.monetary', '.temp31_worksite_tax'))
                             for name in self.loaded_modules))


if __name__ == '__main__':
    unittest.main()
