"""Deterministic mass playtests against an independent reference model (pure stdlib).

Run: python -m unittest discover -s tests -p 'test_*_playtest.py' -v
"""
from collections import deque
import copy
import importlib.util
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest


PROJECT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('logic_game_under_test', PROJECT / 'kittYminesweeper_for_wxz.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
Minesweeper = MODULE.Minesweeper


def make_game(size=9, mines=10):
    temp = tempfile.TemporaryDirectory()
    game = Minesweeper(PROJECT, mode='c', size=size, mine_number=mines)
    game._temp_dir = temp
    game.honorrolleasy = Path(temp.name) / 'easy.csv'
    game.honorrollmedium = Path(temp.name) / 'medium.csv'
    game.honorrolleasy_auto = Path(temp.name) / 'easy_auto.csv'
    game.honorrollmedium_auto = Path(temp.name) / 'medium_auto.csv'
    return game


def neighbors(size, r, c):
    return [
        (nr, nc)
        for nr in range(max(0, r - 1), min(size, r + 2))
        for nc in range(max(0, c - 1), min(size, c + 2))
        if (nr, nc) != (r, c)
    ]


def reference_reveal(game, r, c):
    result = [row[:] for row in game.show]
    if game.ended or game.win or game.flag[r][c] == Minesweeper.FLAG or result[r][c]:
        return 0, result
    if game.mine[r][c]:
        return 1, result
    pending = deque([(r, c)])
    visited = set()
    while pending:
        cr, cc = pending.popleft()
        if (cr, cc) in visited or game.flag[cr][cc] == Minesweeper.FLAG:
            continue
        visited.add((cr, cc))
        result[cr][cc] = 1
        if not any(game.mine[nr][nc] for nr, nc in neighbors(game.size, cr, cc)):
            pending.extend(neighbors(game.size, cr, cc))
    return 0, result


def fixed_board(mines, size=4):
    game = make_game(size, len(mines))
    game.started = 1
    for r, c in mines:
        game.mine[r][c] = 1
        for nr in range(max(0, r - 1), min(size, r + 2)):
            for nc in range(max(0, c - 1), min(size, c + 2)):
                game.clue[nr][nc] += 1
    return game


class LogicPlaytest(unittest.TestCase):
    def test_300_mixed_action_games_against_independent_state_model(self):
        rng = random.Random(2026112904)
        for seed in range(300):
            random.seed(seed + 40000)
            size, mines = rng.choice([(4, 7), (9, 10), (16, 40)])
            game = make_game(size, mines)
            self.addCleanup(game._temp_dir.cleanup)
            model = SimpleNamespace(
                size=size,
                mine=None,
                show=[[0] * size for _ in range(size)],
                flag=[[0] * size for _ in range(size)],
                ended=False,
                win=False,
            )

            def reveal(r, c):
                status, model.show = reference_reveal(model, r, c)
                if status:
                    model.ended = True
                elif not model.ended:
                    model.win = all(
                        model.show[rr][cc] or model.mine[rr][cc]
                        for rr in range(size)
                        for cc in range(size)
                    )
                    if model.win:
                        for rr in range(size):
                            for cc in range(size):
                                if model.mine[rr][cc]:
                                    model.flag[rr][cc] = Minesweeper.FLAG

            def chord(r, c):
                around = neighbors(size, r, c)
                clue = sum(model.mine[nr][nc] for nr, nc in around)
                if sum(model.flag[nr][nc] == Minesweeper.FLAG for nr, nc in around) == clue:
                    for nr, nc in around:
                        if model.ended or model.win:
                            break
                        if model.flag[nr][nc] != Minesweeper.FLAG and not model.show[nr][nc]:
                            reveal(nr, nc)

            first = rng.randrange(size), rng.randrange(size)
            game.open_cell(*first)
            model.mine = [row[:] for row in game.mine]
            reveal(*first)

            for action in range(120):
                r, c = rng.randrange(size), rng.randrange(size)
                right = rng.random() < 0.45
                if not model.ended and not model.win:
                    if not right:
                        if not model.show[r][c]:
                            reveal(r, c)
                        elif sum(model.mine[nr][nc] for nr, nc in neighbors(size, r, c)) > 0:
                            chord(r, c)
                    elif not model.show[r][c]:
                        model.flag[r][c] = 0 if model.flag[r][c] else 1
                    elif sum(model.mine[nr][nc] for nr, nc in neighbors(size, r, c)) > 0:
                        chord(r, c)
                    for rr in range(size):
                        for cc in range(size):
                            if model.show[rr][cc]:
                                model.flag[rr][cc] = 0
                (game.toggle_flag if right else game.open_cell)(r, c)
                with self.subTest(seed=seed, action=action, right=right, cell=(r, c)):
                    self.assertEqual(game.show, model.show)
                    self.assertEqual(game.flag, model.flag)
                    self.assertEqual(bool(game.ended), model.ended)
                    self.assertEqual(bool(game.win), model.win)

    def test_1000_board_generation_and_first_clicks(self):
        rng = random.Random(2026112901)
        for seed in range(1000):
            random.seed(seed)
            size = rng.choice([4, 5, 9, 16, 20])
            mines = rng.choice([1, max(1, size * size // 6), size * size - 9])
            r, c = rng.randrange(size), rng.randrange(size)
            with self.subTest(seed=seed, size=size, mines=mines, first=(r, c)):
                game = make_game(size, mines)
                try:
                    game.start(size, mines, r, c)
                    self.assertEqual(sum(sum(row) for row in game.mine), mines)
                    self.assertFalse(any(game.mine[nr][nc] for nr, nc in [(r, c)] + neighbors(size, r, c)))
                    for nr in range(size):
                        for nc in range(size):
                            if not game.mine[nr][nc]:
                                self.assertEqual(
                                    game.clue[nr][nc],
                                    sum(game.mine[ar][ac] for ar, ac in neighbors(size, nr, nc)),
                                )
                    status, expected = reference_reveal(game, r, c)
                    self.assertEqual(game.sweep(r, c), status)
                    self.assertEqual(game.show, expected)
                    self.assertFalse(any(game.show[rr][cc] and game.mine[rr][cc] for rr in range(size) for cc in range(size)))
                finally:
                    game._temp_dir.cleanup()

    def test_500_flagged_flood_fills_against_queue_oracle(self):
        rng = random.Random(2026112902)
        for seed in range(500):
            random.seed(seed + 10000)
            size = rng.choice([4, 9, 16])
            mines = max(1, size * size // 7)
            game = make_game(size, mines)
            try:
                r, c = rng.randrange(size), rng.randrange(size)
                game.start(size, mines, r, c)
                for _ in range(size * size // 5):
                    game.flag[rng.randrange(size)][rng.randrange(size)] = rng.choice([0, 1])
                with self.subTest(seed=seed):
                    for _ in range(15):
                        r, c = rng.randrange(size), rng.randrange(size)
                        status, expected = reference_reveal(game, r, c)
                        self.assertEqual(game.sweep(r, c), status)
                        self.assertEqual(game.show, expected)
            finally:
                game._temp_dir.cleanup()

    def test_200_complete_safe_games_win_and_restart(self):
        rng = random.Random(2026112903)
        for seed in range(200):
            random.seed(seed + 20000)
            size, mines = rng.choice([(4, 7), (9, 10), (16, 40)])
            game = make_game(size, mines)
            try:
                game.open_cell(rng.randrange(size), rng.randrange(size))
                safe = [(r, c) for r in range(size) for c in range(size) if game.mine[r][c] == 0]
                rng.shuffle(safe)
                for cell in safe:
                    game.open_cell(*cell)
                with self.subTest(seed=seed):
                    self.assertTrue(game.win)
                    self.assertFalse(game.ended)
                    self.assertFalse(game.running)
                    self.assertEqual(game.get_state()['mines_remaining'], 0)
                    final = copy.deepcopy(game.show)
                    for r in range(size):
                        for c in range(size):
                            if game.mine[r][c]:
                                game.open_cell(r, c)
                                game.toggle_flag(r, c)
                    self.assertEqual(game.show, final)
                    game.remake()
                    self.assertEqual((game.started, game.win, game.ended), (0, 0, 0))
                    self.assertFalse(any(any(row) for row in game.show))
                    self.assertFalse(any(any(row) for row in game.mine))
                    self.assertFalse(any(any(row) for row in game.flag))
                    self.assertEqual(game.elapsed_time, 0)
            finally:
                game._temp_dir.cleanup()

    def test_200_losses_are_terminal_and_report_wrong_flags(self):
        for seed in range(200):
            random.seed(seed + 30000)
            game = make_game()
            try:
                game.open_cell(4, 4)
                safe_closed = [
                    (r, c)
                    for r in range(game.size)
                    for c in range(game.size)
                    if game.mine[r][c] == 0 and game.show[r][c] == 0
                ]
                if safe_closed:
                    game.toggle_flag(*safe_closed[0])
                mine = next((r, c) for r in range(game.size) for c in range(game.size) if game.mine[r][c])
                game.open_cell(*mine)
                with self.subTest(seed=seed):
                    self.assertTrue(game.ended)
                    self.assertFalse(game.win)
                    self.assertFalse(game.running)
                    self.assertEqual(game.hit_cell, mine)
                    compact = game.compact_rows()
                    self.assertEqual(compact[mine[0]][mine[1]], '*')
                    if safe_closed:
                        wr, wc = safe_closed[0]
                        self.assertEqual(compact[wr][wc], '!')
                    snapshot = copy.deepcopy(game.show), copy.deepcopy(game.flag)
                    for r, c in [(0, 0), mine, (8, 8)]:
                        game.open_cell(r, c)
                        game.toggle_flag(r, c)
                    self.assertEqual(game.show, snapshot[0])
                    self.assertEqual(game.flag, snapshot[1])
            finally:
                game._temp_dir.cleanup()

    def test_single_flag_toggle_no_multi_flag_cycling_and_preclick_protection(self):
        game = make_game()
        self.addCleanup(game._temp_dir.cleanup)
        for expected in (1, 0, 1, 0):
            game.toggle_flag(0, 0)
            self.assertEqual(game.flag[0][0], expected)
            self.assertEqual(game.get_state()['flags_count'], expected)
            if expected == 1:
                game.open_cell(0, 0)
                self.assertEqual(game.started, 0)
        game.toggle_flag(8, 8)
        game.open_cell(0, 0)
        self.assertEqual(game.flag[8][8], 1)
        self.assertFalse(game.show[8][8])

    def test_chord_on_left_and_right_click_and_wrong_flag_loss(self):
        game = fixed_board([(0, 0)])
        self.addCleanup(game._temp_dir.cleanup)
        game.open_cell(1, 1)
        game.toggle_flag(0, 0)
        game.toggle_flag(1, 1)  # right-click chord
        self.assertTrue(game.win)

        game2 = fixed_board([(0, 0)])
        self.addCleanup(game2._temp_dir.cleanup)
        game2.open_cell(1, 1)
        game2.toggle_flag(0, 1)  # wrong flag
        game2.open_cell(1, 1)    # left-click chord
        self.assertTrue(game2.ended)
        self.assertEqual(game2.hit_cell, (0, 0))

    def test_invalid_generation_and_difficulty_inputs_reject_without_mutation(self):
        game = make_game()
        self.addCleanup(game._temp_dir.cleanup)
        previous = copy.deepcopy(game.mine)
        for args in [(0, 0, 0, 0), (9, -1, 0, 0), (9, 10, -1, 0),
                     (9, 10, 9, 0), (4, 8, 1, 1), (9, 78, 0, 0)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                game.start(*args)
            self.assertEqual(game.mine, previous)

        for kwargs in [
            {'mode': 'expert'},
            {'mode': 'c', 'size': 3, 'mine_number': 1},
            {'mode': 'c', 'size': 4, 'mine_number': 0},
            {'mode': 'c', 'size': 4, 'mine_number': 8},
            {'mode': 'c', 'size': 4.5, 'mine_number': 2},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                game.set_difficulty(**kwargs)

    def test_auto_flag_saturated_numbers_only(self):
        game = fixed_board([(0, 0), (3, 0), (3, 3)], size=4)
        self.addCleanup(game._temp_dir.cleanup)
        for cell in ((1, 0), (0, 1), (1, 1), (2, 0), (2, 1)):
            game.open_cell(*cell)
        self.assertEqual(game.flag[0][0], 0)
        flagged = game.set_auto_flag(True)
        self.assertEqual(flagged, 1)
        self.assertEqual(game.flag[0][0], 1)
        self.assertEqual(game.flag[3][0], 0)
        self.assertEqual(game.flag[3][3], 0)

        game.open_cell(3, 1)
        self.assertEqual(game.flag[3][0], 1)
        self.assertEqual(game.flag[3][3], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
