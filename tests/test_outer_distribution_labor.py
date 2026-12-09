"""Synthetic pointwise Frisch allocation, with no HA or original scientific calls."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

sys.dont_write_bytecode = True
import numpy as np

SOURCE = Path(__file__).resolve().parents[1] / 'src/ch5_two_asset_hank/multi_province'
NS = '_ch5_distribution_labor_checks'


def load(name):
    qualified = NS + '.' + name
    if qualified not in sys.modules:
        spec = importlib.util.spec_from_file_location(qualified, SOURCE / (name + '.py'))
        module = importlib.util.module_from_spec(spec)
        sys.modules[qualified] = module
        spec.loader.exec_module(module)
    return sys.modules[qualified]


class DistributionLaborTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = ModuleType(NS)
        package.__path__ = [str(SOURCE)]
        sys.modules[NS] = package
        cls.dist = load('outer_distribution_labor')
        cls.snap = load('outer_consumption_snapshot')
        cls.a1 = load('outer_a1_scale')
        cls.binding = load('temp31_binding_skeleton')
        cls.turn = load('outer_one_turn')

    @classmethod
    def tearDownClass(cls):
        for name in tuple(sys.modules):
            if name == NS or name.startswith(NS + '.'):
                del sys.modules[name]

    def fixture(self, *, c_values=((1., 4.), (2., 8.)), density_factor=1,
                density_values=(.5, 1.5)):
        import hashlib
        order, h = ('A', 'B'), (4, 8)
        rows = [dict(name=name, N=h[i], wjt=(2, 4)[i], tau=(.25, .5)[i]) for i, name in enumerate(order)]
        raw = json.dumps(rows, separators=(',', ':')).encode()
        context = self.binding.BindingContext(
            'TOY_DISTRIBUTION_LABOR', order, 2, hashlib.sha256(raw).hexdigest(), '2'*64, '3'*64)
        ratios = tuple(self.a1.OriginEmploymentRatio(
            context, name, (.5, .25)[i], 'TOY_H', 'TOY_P_' + name) for i, name in enumerate(order))
        scales = self.a1.prepare_a1_scales(context, raw, ratios, h_unit_id='TOY_H')
        requests = tuple(SimpleNamespace(context=context, origin_index=i, inputs=object()) for i in range(2))
        snapshots = tuple(self.snap.capture_consumption_snapshot(
            request, np.array(c_values[i]).reshape(1, 1, 2),
            np.array(density_values, dtype=float).reshape(1, 1, 2)*density_factor,
            .5, '3'*64, np=np)
            for i, request in enumerate(requests))
        values = SimpleNamespace(ct=(3.25, 6.5), household_lt=(.5, 1), at=(2, 3),
            bt=(1, 2), at_tax=(.25, -.5), converged=(True, True),
            diagnostics=tuple(dict(scope=self.turn.O2_SCOPE, origin=name, origin_index=i,
                iteration=2, entering_snapshot_sha256=context.snapshot_sha256,
                scientific_execution_verified=False) for i, name in enumerate(order)))
        flags = dict(scope=self.turn.O2_SCOPE, consumer_ready=False,
                     real_execution_enabled=False, formal_ha_accepted=False)
        prepared = SimpleNamespace(context=context, entering_snapshot=raw, requests=requests, **flags)
        batch = SimpleNamespace(prepared=prepared, household_outputs=values,
                                consumption_snapshots=snapshots, **flags)
        return dict(household_batch=batch, scales=scales, entering_firm_wages=(2, 4),
            destination_taxes=(.25, .5), phi_destination_origin=((1, 1), (1, 1)),
            sigma_destination_origin=((0, 0), (0, 0)), gamma_c=1, phi_l=1, np=np)

    def prepare(self, args):
        return self.dist.prepare_distribution_labor_stage(**args)

    def test_pointwise_kernel_then_g_sum_matches_hand_calculated_matrix(self):
        stage = self.prepare(self.fixture())
        self.assertEqual(stage.source.labor_destination_origin, ((2.625, 2.625), (3.5, 3.5)))
        self.assertEqual(stage.source.semantics, self.a1.SOURCE_DISTRIBUTION_H_LABOR)

    def test_aggregate_ct_is_not_used_in_the_frisch_formula(self):
        args = self.fixture()
        first = self.prepare(args)
        args['household_batch'].household_outputs.ct = (999, 888)
        second = self.prepare(args)
        self.assertEqual(first.source.labor_destination_origin, second.source.labor_destination_origin)
        self.assertNotEqual(first.consumption_input, second.consumption_input)

    def test_constant_c_reduces_to_original_kernel_with_nonunit_powers(self):
        args = self.fixture(c_values=((4., 4.), (16., 16.)))
        stage = self.prepare({**args, 'gamma_c': 2, 'phi_l': 2,
            'phi_destination_origin': ((.375, .375), (.5, .5))})
        self.assertEqual(stage.source.labor_destination_origin, ((2, 1), (2, 1)))

    def test_a1_applies_p_once_after_original_h_scaled_matrix(self):
        args = self.fixture()
        stage = self.prepare(args)
        scaled = self.a1.apply_a1_employment_scale(args['scales'], stage.source)
        self.assertEqual(scaled.labor_destination_origin, ((1.3125, .65625), (1.75, .875)))
        self.assertEqual(scaled.labor_by_destination, (1.96875, 2.625))
        self.assertFalse(scaled.producer_execution_verified)

    def test_original_density_is_not_renormalized(self):
        normal = self.prepare(self.fixture()).source.labor_destination_origin
        doubled = self.prepare(self.fixture(density_factor=2)).source.labor_destination_origin
        self.assertEqual(doubled, tuple(tuple(2*v for v in row) for row in normal))

    def test_signed_original_density_is_integrated_without_clipping(self):
        args = self.fixture(density_values=(-.25, 2.))
        snapshots = args['household_batch'].consumption_snapshots
        before = tuple((s.consumption.tobytes(), s.density.tobytes(),
                        s.cell_weight.hex(), s.snapshot_sha256) for s in snapshots)
        stage = self.prepare(args)
        self.assertEqual(stage.source.labor_destination_origin, ((.75, .75), (1., 1.)))
        scaled = self.a1.apply_a1_employment_scale(args['scales'], stage.source)
        self.assertEqual(scaled.labor_destination_origin, ((.375, .1875), (.5, .25)))
        self.assertFalse(scaled.scientific_acceptance)
        after = tuple((s.consumption.tobytes(), s.density.tobytes(),
                       s.cell_weight.hex(), s.snapshot_sha256) for s in snapshots)
        self.assertEqual(before, after)

    def test_tiny_negative_original_density_is_retained(self):
        negative_value = -2.0 ** -60
        args = self.fixture(density_values=(negative_value, 2.))
        snapshots = args['household_batch'].consumption_snapshots
        before = tuple(s.density.tobytes() for s in snapshots)
        self.prepare(args)
        self.assertEqual(before, tuple(s.density.tobytes() for s in snapshots))
        self.assertTrue(all(float(s.density.flat[0]) == negative_value
                            and not s.density.flags.writeable for s in snapshots))

    def test_destination_tax_and_migration_wedge_keep_original_direction(self):
        args = self.fixture()
        stage = self.prepare({**args, 'sigma_destination_origin': ((0, 0), (.25, 0))})
        self.assertEqual(stage.source.labor_destination_origin, ((2.625, 2.625), (1.75, 3.5)))

    def test_no_aggregate_or_partial_snapshot_fallback_is_allowed(self):
        for snapshots in (None, (), (None, None)):
            args = self.fixture()
            args['household_batch'].consumption_snapshots = snapshots
            with self.subTest(snapshots=snapshots), self.assertRaisesRegex(
                    ValueError, 'COMPLETE_RAW_CONSUMPTION_SNAPSHOTS_REQUIRED'):
                self.prepare(args)

    def test_swapped_snapshot_cannot_be_consumed_by_another_origin(self):
        args = self.fixture()
        args['household_batch'].consumption_snapshots = tuple(reversed(
            args['household_batch'].consumption_snapshots))
        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_REQUEST_OR_INPUT_CHANGED'):
            self.prepare(args)

    def test_missing_snapshot_pins_cannot_be_passed_to_a1(self):
        args = self.fixture()
        source = self.prepare(args).source
        with self.assertRaisesRegex(ValueError, 'COMPLETE_CONSUMPTION_SNAPSHOT_PINS_REQUIRED'):
            self.a1.apply_a1_employment_scale(args['scales'], replace(
                source, consumption_snapshot_sha256_by_origin=None))

    def test_entering_price_or_tax_relabel_is_rejected(self):
        args = self.fixture()
        for change in (dict(entering_firm_wages=(4, 2)), dict(destination_taxes=(.5, .25))):
            with self.subTest(change=change), self.assertRaisesRegex(
                    ValueError, 'ENTERING_LABOR_PRICES_MISMATCH'):
                self.prepare({**args, **change})

    def test_invalid_c_density_and_power_domains_are_not_clipped(self):
        with self.assertRaisesRegex(ValueError, 'POSITIVE_C_NONNEGATIVE_ORIGINAL_G_REQUIRED'):
            self.prepare(self.fixture(c_values=((0., 4.), (2., 8.))))
        with self.assertRaisesRegex(ValueError, 'FINITE_NONNEGATIVE_LABOR_REQUIRED'):
            self.prepare(self.fixture(density_factor=-1))
        args = self.fixture()
        for change in (dict(gamma_c=True), dict(phi_l=0),
                       dict(phi_destination_origin=((0, 1), (1, 1))),
                       dict(sigma_destination_origin=((1, 0), (0, 0)))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.prepare({**args, **change})

    def test_zero_wage_base_stays_zero_without_column_normalization(self):
        args = self.fixture()
        stage = self.prepare({**args, 'sigma_destination_origin': ((.75, .75), (0, 0))})
        self.assertEqual(stage.source.labor_destination_origin[0], (0, 0))
        self.assertEqual(stage.source.labor_destination_origin[1], (3.5, 3.5))

    def test_no_model_package_or_original_labor_producer_is_imported(self):
        self.prepare(self.fixture())
        self.assertFalse(any(n.startswith('ch5_two_asset_hank') for n in sys.modules))
        self.assertFalse(any(NS + '.' + name in sys.modules for name in (
            'temp31_worksite_tax', 'firm', 'wage', 'outer_ha_batch_adapter', 'one_turn')))

    def test_distribution_stage_reaches_existing_one_turn_and_rejects_swapped_snapshots(self):
        helper_path = Path(__file__).with_name('test_outer_one_turn.py')
        spec = importlib.util.spec_from_file_location('_ch5_existing_turn_fixture', helper_path)
        helpers = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helpers)
        fixture_class = helpers.OuterOneTurnTests
        fixture_class.setUpClass()
        try:
            args = fixture_class().fixture()
            distribution = helpers.load('outer_distribution_labor')
            snapshots = helpers.load('outer_consumption_snapshot')
            batch, context = args['household_batch'], args['scales'].context
            requests = tuple(SimpleNamespace(context=context, origin_index=i, inputs=object())
                             for i in range(2))
            batch.prepared.requests = requests
            batch.consumption_snapshots = tuple(snapshots.capture_consumption_snapshot(
                request, np.array([1., 4.]).reshape(1, 1, 2),
                np.array([.5, 1.5]).reshape(1, 1, 2), .5, context.grid_sha256, np=np)
                for request in requests)
            old = args['labor']
            stage = distribution.prepare_distribution_labor_stage(
                batch, args['scales'], old.entering_firm_wages_input,
                old.destination_taxes_input, old.phi_destination_origin,
                old.sigma_destination_origin, gamma_c=2, phi_l=5, np=np)
            adapted = fixture_class.a1.apply_a1_employment_scale(args['scales'], stage.source)
            firms = tuple(replace(f, lt_supply_input=adapted.labor_by_destination[i],
                values={**f.values, 'Lt': adapted.labor_by_destination[i]})
                for i, f in enumerate(args['firms']))
            args.update(labor=stage, firms=firms)
            result = fixture_class.turn.assemble_precomputed_outer_one_turn(**args)
            self.assertEqual(result.a1_labor.labor_by_destination, adapted.labor_by_destination)
            self.assertEqual(result.household_values['ct'], (1, 2))
            self.assertFalse(result.scientific_acceptance)
            batch.consumption_snapshots = tuple(reversed(batch.consumption_snapshots))
            with self.assertRaisesRegex(ValueError, 'DISTRIBUTION_LABOR_SNAPSHOT_HANDOFF_MISMATCH'):
                fixture_class.turn.assemble_precomputed_outer_one_turn(**args)
        finally:
            fixture_class.tearDownClass()


if __name__ == '__main__':
    unittest.main(verbosity=2)
