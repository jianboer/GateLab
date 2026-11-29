"""Offscreen desktop workflow tests, also runnable on a desktop session."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import time
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
import model
from window import MainWindow


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from main import configure_app
        configure_app(cls.app)

    def setUp(self):
        self.window = MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.dirty = False
        self.window.close()
        self.app.processEvents()

    def wait_job(self):
        deadline = time.monotonic() + 30
        while self.window.process is not None and time.monotonic() < deadline:
            self.app.processEvents()
            QTest.qWait(30)
        self.assertIsNone(self.window.process, '后台求解未结束')

    def test_edit_invalidates_result_and_solver_updates_views(self):
        self.window.editor.budget.setValue(.1)
        QTest.mouseClick(self.window.solve_button, Qt.LeftButton)
        self.wait_job()
        self.assertTrue(self.window.result['validated'])
        self.assertEqual(len(self.window.gantt.result['gate_ids']), 12)
        self.window.editor.flights.item(0, 4).setText('220')
        self.app.processEvents()
        self.assertIsNone(self.window.result)
        self.assertTrue(self.window.dirty)

    def test_dynamic_playback_and_scene_roundtrip(self):
        self.window.dynamic.setChecked(True)
        self.window.editor.budget.setValue(.1)
        self.window.start_solve()
        self.wait_job()
        self.assertEqual(len(self.window.result['events']), 2)
        self.window.timeline.setValue(480)
        self.assertEqual(self.window.airport.snapshot['case']['flights'][0]['arrival'], 515)
        self.window.next_event()
        self.assertGreater(self.window.timeline.value(), 480)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.gatesched'
            model.save_scene(path, self.window.case, self.window.options(), self.window.results)
            case, options, results = model.load_scene(path)
            self.assertEqual(len(results[0]['events']), 2)
            self.assertEqual(case['flights'][0]['arrival'], 480)

    def test_compare_produces_four_selectable_results(self):
        self.window.editor.budget.setValue(.1)
        self.window.start_solve(compare=True)
        self.wait_job()
        self.assertEqual(len(self.window.results), 4)
        self.assertTrue(all(r['validated'] for r in self.window.results))
        self.window.select_result(0)
        self.assertEqual(self.window.result['algorithm'], 'greedy')

    def test_cancel_releases_process_and_unlocks_inputs(self):
        self.window.editor.algorithm.setCurrentIndex(3)
        self.window.editor.budget.setValue(20)
        self.window.start_solve()
        self.assertIsNotNone(self.window.process)
        self.window.stop_job()
        self.assertIsNone(self.window.process)
        self.assertTrue(self.window.editor.isEnabled())
        self.assertTrue(self.window.dynamic.isEnabled())

    def test_static_mode_stays_selected_when_clicked_again(self):
        QTest.mouseClick(self.window.static, Qt.LeftButton)
        self.assertTrue(self.window.static.isChecked())
        self.assertFalse(self.window.dynamic.isChecked())


if __name__ == '__main__': unittest.main()
