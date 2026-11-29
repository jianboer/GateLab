"""Boundary, optimality, replay and portable-file contracts."""
import copy
import itertools
import tempfile
import unittest
from pathlib import Path

import model
import solver


def fixture():
    return {'name': '边界案例', 'gates': [
        {'gate_id': 'B01', 'kind': 'bridge', 'size': 'large', 'deplane_minutes': 5},
        {'gate_id': 'R01', 'kind': 'remote', 'size': 'large', 'deplane_minutes': 20}],
        'flights': [
            {'flight_id': 'F01', 'arrival': 480, 'departure': 540, 'size': 'large', 'passengers': 100},
            {'flight_id': 'F02', 'arrival': 540, 'departure': 600, 'size': 'small', 'passengers': 50},
            {'flight_id': 'F03', 'arrival': 500, 'departure': 530, 'size': 'small', 'passengers': 10}]}


class CoreTests(unittest.TestCase):
    def test_time_keeps_next_day(self):
        self.assertEqual(model.parse_time('1+01:15'), 1515)
        self.assertEqual(model.format_time(1515), '1+01:15')
        with self.assertRaises(ValueError): model.parse_time('08:99')

    def test_validation_reports_duplicates_and_bad_interval(self):
        case = fixture()
        case['flights'][1].update(flight_id='F01', departure=1)
        with self.assertRaisesRegex(ValueError, '重复'): model.validate(case)
        case['flights'][1]['flight_id'] = 'F02'
        with self.assertRaisesRegex(ValueError, '离开'): model.validate(case)

    def test_four_algorithms_respect_half_open_boundary_and_cost(self):
        for algorithm in solver.ALGORITHMS:
            result = solver.run(fixture(), {'algorithm': algorithm, 'seconds': .15, 'seed': 7})
            self.assertEqual(result['total_cost'], 950, algorithm)
            self.assertEqual(result['gate_ids'], ['B01', 'B01', 'R01'])
            self.assertTrue(result['validated'])

    def test_exact_search_matches_independent_enumeration(self):
        case = fixture()
        case['flights'][1].update(arrival=510, passengers=160)
        case['flights'][2]['departure'] = 510
        optimum = float('inf')
        for x in itertools.product(range(2), repeat=3):
            valid = all(x[i] != x[j] or a['departure'] <= b['arrival'] or b['departure'] <= a['arrival']
                        for i, a in enumerate(case['flights']) for j, b in enumerate(case['flights']) if i < j)
            if valid:
                optimum = min(optimum, sum(f['passengers'] * case['gates'][j]['deplane_minutes']
                                            for f, j in zip(case['flights'], x)))
        for algorithm in ('backtracking', 'branch_bound'):
            result = solver.run(case, {'algorithm': algorithm, 'seconds': 1})
            self.assertEqual(result['total_cost'], optimum)
            self.assertEqual(result['status'], 'optimal')

    def test_small_gate_cannot_take_large_aircraft(self):
        case = fixture()
        case['gates'][0]['size'] = 'small'
        result = solver.run(case, {'algorithm': 'branch_bound', 'seconds': 1})
        self.assertEqual(result['gate_ids'][0], 'R01')

    def test_timeout_does_not_claim_optimality(self):
        result = solver.run(fixture(), {'algorithm': 'backtracking', 'seconds': 0})
        self.assertEqual(result['status'], 'timeout')
        self.assertEqual(result['total_cost'], 950)

    def test_infeasible_is_proven_only_by_search(self):
        case = fixture()
        case['gates'] = case['gates'][:1]
        result = solver.run(case, {'algorithm': 'branch_bound', 'seconds': 1})
        self.assertEqual(result['status'], 'infeasible')
        self.assertEqual(result['gate_ids'], [])

    def test_dynamic_replay_freezes_arrived_aircraft(self):
        case = fixture()
        case['flights'][1]['delay'] = 0
        case['flights'][0]['delay'] = 50
        result = solver.run(case, {'algorithm': 'branch_bound', 'seconds': .1, 'dynamic': True})
        self.assertEqual(len(result['snapshots']), 2)
        before = model.snapshot_at(result, 479)
        after = model.snapshot_at(result, 480)
        self.assertEqual(before['case']['flights'][0]['arrival'], 480)
        self.assertEqual(after['case']['flights'][0]['arrival'], 530)
        self.assertEqual(result['events'][0]['time'], 480)
        self.assertEqual(case['flights'][0]['arrival'], 480)
        self.assertTrue(result['validated'])

    def test_result_validator_catches_collision_and_wrong_cost(self):
        case = fixture()
        with self.assertRaisesRegex(ValueError, '冲突'):
            model.validate_assignment(case, ['B01'] * 3)
        self.assertEqual(model.validate_assignment(case, ['B01', 'B01', 'R01']), 950)

    def test_dynamic_preserves_previously_arrived_assignments(self):
        case = fixture()
        case['flights'][1]['delay'] = 30
        result = solver.run(case, {'algorithm': 'genetic', 'seconds': .02, 'dynamic': True})
        self.assertEqual(result['events'][0]['frozen'], [0, 2])
        initial, final = result['snapshots']
        self.assertEqual(initial['gate_ids'][0], final['gate_ids'][0])
        self.assertEqual(initial['gate_ids'][2], final['gate_ids'][2])

    def test_improved_greedy_can_improve_over_arrival_baseline(self):
        case = fixture()
        case['flights'][0]['passengers'] = 10
        case['flights'][2]['passengers'] = 100
        original = solver.run(case, {'algorithm': 'greedy', 'version': 1})
        improved = solver.run(case, {'algorithm': 'greedy', 'version': 2})
        self.assertLess(improved['total_cost'], original['total_cost'])

    def test_scene_round_trip_and_csv(self):
        case = fixture()
        result = solver.run(case, {'algorithm': 'greedy'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '案例.gatesched'
            model.save_scene(path, case, {'algorithm': 'greedy'}, [result])
            loaded, options, results = model.load_scene(path)
            self.assertEqual(loaded['flights'][0]['passengers'], 100)
            self.assertEqual(loaded['flights'][1]['arrival'], 540)
            self.assertEqual(results[0]['total_cost'], 950)
            csv_path = Path(directory) / '航班.csv'
            csv_path.write_text('flight_id,arrival,departure,size,passengers\nCA01,08:00,09:00,large,120\n', encoding='utf-8-sig')
            rows = model.import_table(csv_path, 'flights')
            self.assertEqual(rows[0]['arrival'], 480)

    def test_excel_template_import_preserves_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'flights.xlsx'
            model.write_template(path, 'flights')
            rows = model.import_table(path, 'flights')
            self.assertEqual(rows[0]['flight_id'], 'CA1521')
            self.assertEqual(rows[0]['arrival'], 480)
            self.assertEqual(rows[0]['passengers'], 218)


if __name__ == '__main__': unittest.main()
