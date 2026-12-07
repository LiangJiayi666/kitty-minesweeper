"""Persistence, startup and distribution regression tests; real scores are untouched."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd


PROJECT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('minesweeper_persistence', PROJECT / 'kittYminesweeper_for_wxz.py')
game_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(game_module)


class PersistencePlaytest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.game = game_module.Minesweeper(PROJECT, mode='e')
        self.game.honorrolleasy = self.directory / 'easy.csv'
        self.game.honorrollmedium = self.directory / 'medium.csv'
        self.game.honorrolleasy_auto = self.directory / 'easy_auto.csv'
        self.game.honorrollmedium_auto = self.directory / 'medium_auto.csv'
        self.game.elapsed_time = 12345

    def test_missing_score_file_created_for_both_modes(self):
        for mode, filename in [('e', self.game.honorrolleasy), ('m', self.game.honorrollmedium)]:
            self.game.set_difficulty(mode)
            self.game.elapsed_time = 12345
            self.game.save_score()
            frame = pd.read_csv(filename)
            self.assertEqual(list(frame.columns), ['time', 'date'])
            self.assertEqual(list(frame.time), [12.345])
            self.assertRegex(frame.date.iloc[0], r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')
            self.assertIsNone(self.game.last_warning)

    def test_250_consecutive_wins_keep_fastest_ten(self):
        rng = random.Random(20261129)
        timings = [rng.randrange(1, 300000) for _ in range(250)]
        for elapsed in timings:
            self.game.elapsed_time = elapsed
            self.game.save_score()
        result = pd.read_csv(self.game.honorrolleasy)
        self.assertEqual(result.time.tolist(), sorted(t / 1000 for t in timings)[:10])
        self.assertIsNone(self.game.last_warning)

    def test_old_score_precision_and_dates_retained(self):
        self.game.honorrolleasy.write_text('time,date\n1.123456,2024-12-23 10:02\n', encoding='utf-8')
        self.game.save_score()
        result = pd.read_csv(self.game.honorrolleasy)
        self.assertAlmostEqual(result.time.iloc[0], 1.123456)
        self.assertEqual(result.date.iloc[0], '2024-12-23 10:02')

    def test_custom_modes_never_save(self):
        self.game.set_difficulty('c', size=10, mine_number=15)
        self.game.elapsed_time = 12345
        self.game.save_score()
        self.assertEqual(list(self.directory.iterdir()), [])
        self.assertIsNone(self.game.last_warning)

    def test_unreadable_destination_warns_instead_of_crashing(self):
        self.game.honorrolleasy.mkdir()
        with contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIsNotNone(self.game.last_warning)

    def test_permission_error_warns_instead_of_crashing(self):
        with patch.object(pd.DataFrame, 'to_csv', side_effect=PermissionError('read only')), \
             contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIn('成绩保存失败', self.game.last_warning)

    def test_failed_partial_write_preserves_existing_scores(self):
        contents = 'time,date\n1.5,2024-12-23 10:02\n'
        self.game.honorrolleasy.write_text(contents, encoding='utf-8')

        def partial_write(destination, **kwargs):
            if hasattr(destination, 'write'):
                destination.write('time,date\nBROKEN')
            else:
                Path(destination).write_text('time,date\nBROKEN', encoding='utf-8')
            raise OSError('simulated disk full after partial write')

        with patch.object(pd.DataFrame, 'to_csv', side_effect=partial_write), \
             contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIsNotNone(self.game.last_warning)
        self.assertEqual(self.game.honorrolleasy.read_text(encoding='utf-8'), contents)
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ['easy.csv'])

    def test_replace_failure_preserves_existing_scores_and_cleans_temp(self):
        contents = 'time,date\n1.5,2024-12-23 10:02\n'
        self.game.honorrolleasy.write_text(contents, encoding='utf-8')
        with patch.object(Path, 'replace', side_effect=PermissionError('destination locked')), \
             contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIsNotNone(self.game.last_warning)
        self.assertEqual(self.game.honorrolleasy.read_text(encoding='utf-8'), contents)
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ['easy.csv'])

    def test_empty_and_invalid_csv_warn_preserve_original(self):
        for contents in ['', 'time,date\n"unterminated', 'wrong,header\nfoo,bar\n']:
            with self.subTest(contents=contents):
                self.game.last_warning = None
                self.game.honorrolleasy.write_text(contents, encoding='utf-8')
                with contextlib.redirect_stderr(io.StringIO()):
                    self.game.save_score()
                self.assertIsNotNone(self.game.last_warning)
                self.assertEqual(self.game.honorrolleasy.read_text(encoding='utf-8'), contents)

    def test_non_numeric_existing_time_does_not_raise(self):
        contents = 'time,date\nnot-a-time,2026-11-01 12:00\n'
        self.game.honorrolleasy.write_text(contents, encoding='utf-8')
        with contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIsNotNone(self.game.last_warning)
        self.assertEqual(self.game.honorrolleasy.read_text(encoding='utf-8'), contents)

    def test_invalid_numeric_scores_warn_and_preserve(self):
        for invalid in ['NaN', '-1', 'inf', '-inf', '']:
            with self.subTest(invalid=invalid):
                self.game.last_warning = None
                contents = f'time,date\n{invalid},2026-11-01 12:00\n'
                self.game.honorrolleasy.write_text(contents, encoding='utf-8')
                with contextlib.redirect_stderr(io.StringIO()):
                    self.game.save_score()
                self.assertIsNotNone(self.game.last_warning)
                self.assertEqual(self.game.honorrolleasy.read_text(encoding='utf-8'), contents)

    def test_header_only_score_accepts_new_result(self):
        self.game.honorrolleasy.write_text('time,date\n', encoding='utf-8')
        self.game.save_score()
        self.assertEqual(pd.read_csv(self.game.honorrolleasy).time.tolist(), [12.345])
        self.assertIsNone(self.game.last_warning)

    def test_non_utf8_score_warns_instead_of_crashing(self):
        self.game.honorrolleasy.write_bytes(b'time,date\n12,\xff\xfe\n')
        with contextlib.redirect_stderr(io.StringIO()):
            self.game.save_score()
        self.assertIsNotNone(self.game.last_warning)

    def test_auto_flag_and_manual_scores_save_to_separate_leaderboards(self):
        # Manual game saves to honorrolleasy / honorrollmedium
        self.game.set_difficulty('e')
        self.game.elapsed_time = 25000
        self.game.used_auto_flag = False
        self.game.save_score()
        # Mid-game auto-flag usage routes score to honorrolleasy_auto even if toggled off before win
        self.game.open_cell(4, 4)
        self.game.set_auto_flag(True)
        self.assertTrue(self.game.used_auto_flag)
        self.game.set_auto_flag(False)
        self.assertTrue(self.game.used_auto_flag)
        self.game.elapsed_time = 10000
        self.game.save_score()

        # Medium auto-flag saves to honorrollmedium_auto
        self.game.set_difficulty('m')
        self.game.set_auto_flag(True)
        self.game.elapsed_time = 30000
        self.game.save_score()

        lb = self.game.get_leaderboard()
        self.assertEqual([r['time'] for r in lb['easy']], [25.0])
        self.assertEqual([r['time'] for r in lb['easy_auto']], [10.0])
        self.assertEqual(lb['medium'], [])
        self.assertEqual([r['time'] for r in lb['medium_auto']], [30.0])


class StartupAndDistribution(unittest.TestCase):
    def test_difficulty_presets_and_custom_boundaries(self):
        game = game_module.Minesweeper(PROJECT, mode=' E ')
        self.assertEqual((game.mode, game.size, game.mine_number), ('e', 9, 10))
        game.set_difficulty(' M ')
        self.assertEqual((game.mode, game.size, game.mine_number), ('m', 16, 40))
        game.set_difficulty('c', size=4, mine_number=1)
        self.assertEqual((game.mode, game.size, game.mine_number), ('c', 4, 1))
        game.set_difficulty('c', size=4, mine_number=7)
        self.assertEqual((game.mode, game.size, game.mine_number), ('c', 4, 7))

    def test_main_starts_web_directly_without_cli_prompt(self):
        fake_server = MagicMock()
        fake_server.server_port = 18788
        with patch('builtins.input', side_effect=AssertionError('不应触发命令行输入')), \
             patch.object(game_module, 'start_web_server', return_value=fake_server) as start_srv, \
             patch.object(game_module.webbrowser, 'open') as open_browser, \
             patch.object(game_module.threading.Event, 'wait', side_effect=KeyboardInterrupt), \
             contextlib.redirect_stdout(io.StringIO()):
            game_module.main([])
        start_srv.assert_called_once()
        open_browser.assert_called_once_with('http://127.0.0.1:18788/')
        fake_server.shutdown.assert_called_once()
        fake_server.server_close.assert_called_once()

    def test_default_resource_paths_resolve_against_script(self):
        with tempfile.TemporaryDirectory() as elsewhere, \
             patch.object(game_module.Path, 'cwd', return_value=Path(elsewhere)):
            game = game_module.Minesweeper()
        self.assertEqual(game.base_dir, PROJECT)
        self.assertEqual(game.dashboard_path, PROJECT / 'dashboard.html')
        self.assertEqual(game.honorrolleasy, PROJECT / 'honor_roll_easy.txt')

    def test_notebook_source_is_synchronized(self):
        notebook = json.loads((PROJECT / '扫雷.ipynb').read_text(encoding='utf-8'))
        code = '\n'.join(''.join(cell['source']) for cell in notebook['cells'] if cell['cell_type'] == 'code')
        self.assertEqual(code.strip(), (PROJECT / 'kittYminesweeper_for_wxz.py').read_text(encoding='utf-8').strip())
        compile(code, '扫雷.ipynb', 'exec')

    def test_resource_files_exist(self):
        for name in ['dashboard.html', 'show.gif', 'bomb.gif', 'meow.gif', 'ljoy.gif']:
            with self.subTest(name=name):
                self.assertTrue((PROJECT / name).is_file())


if __name__ == '__main__':
    unittest.main(verbosity=2)
