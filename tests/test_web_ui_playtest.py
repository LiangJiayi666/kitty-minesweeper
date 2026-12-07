"""HTTP server and Web UI regression tests for kittY 扫雷.

Run: python -m unittest discover -s tests -p 'test_web_ui_playtest.py' -v
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


PROJECT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('web_game_under_test', PROJECT / 'kittYminesweeper_for_wxz.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _get_json(url):
    with urlopen(url, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode('utf-8'))


def _post_json(url, payload):
    req = Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode('utf-8'))


class WebUIPlaytest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = MODULE.Minesweeper(PROJECT, mode='e')
        self.game.honorrolleasy = Path(self.temp.name) / 'easy.csv'
        self.game.honorrollmedium = Path(self.temp.name) / 'medium.csv'
        self.game.honorrolleasy_auto = Path(self.temp.name) / 'easy_auto.csv'
        self.game.honorrollmedium_auto = Path(self.temp.name) / 'medium_auto.csv'
        self.server = MODULE.start_web_server(self.game, host='127.0.0.1', port=0)
        self.addCleanup(self._stop_server)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()

    def test_static_html_assets_and_reference_ui_features(self):
        with urlopen(f'{self.base}/', timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode('utf-8')
        # Lavender palette & canvas tiles from reference UI
        for token in (
            '#e7e1f4',
            '#cbbde9',
            '#f3effb',
            '#dcdfe6',
            '#111116',
            'board-header',
            'board-header-center',
            'chkAutoFlag',
            'modeFakeOpen',
            'modeFakeFlag',
            'btnClearFake',
            'btnHighlightClosed',
            'toggleHighlightClosed',
            'drawFakeOpenTile',
            'drawFakeFlagTile',
            '🏆 排行榜',
            '手动榜',
            '自动标雷榜',
        ):
            self.assertIn(token, html)
        # Multi-flag cycling must be absent
        for obsolete in ('BLUE_FLAG', 'YELLOW_FLAG', 'YELLOW_MARK'):
            self.assertNotIn(obsolete, html)

        for gif in ('show.gif', 'meow.gif', 'bomb.gif', 'ljoy.gif'):
            with urlopen(f'{self.base}/assets/{gif}', timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(resp.read().startswith(b'GIF'))

        status, health = _get_json(f'{self.base}/health')
        self.assertEqual(status, 200)
        self.assertEqual(health, {'ok': True})

    def test_state_and_single_flag_and_open_and_difficulty_actions(self):
        status, state = _get_json(f'{self.base}/api/state')
        self.assertEqual(status, 200)
        self.assertEqual((state['mode'], state['rows'], state['cols'], state['mine_number']), ('e', 9, 9, 10))
        self.assertEqual(state['mines_remaining'], 10)
        self.assertEqual(len(state['board']['compact']), 9)
        seq0 = state['board_seq']

        # Conditional polling skips board when unchanged
        status, unchanged = _get_json(f'{self.base}/api/state?since={seq0}')
        self.assertEqual(status, 200)
        self.assertNotIn('board', unchanged)

        # Flag toggles strictly between '?' and 'F' (no cycling)
        status, res = _post_json(f'{self.base}/api/action', {'type': 'flag', 'row': 0, 'col': 0})
        self.assertEqual(status, 200)
        self.assertEqual(res['state']['board']['compact'][0][0], 'F')
        self.assertEqual(res['state']['mines_remaining'], 9)

        status, res = _post_json(f'{self.base}/api/action', {'type': 'flag', 'row': 0, 'col': 0})
        self.assertEqual(status, 200)
        self.assertEqual(res['state']['board']['compact'][0][0], '?')
        self.assertEqual(res['state']['mines_remaining'], 10)

        # Open cell starts game with 3x3 safe zone
        status, res = _post_json(f'{self.base}/api/action', {'type': 'open', 'row': 4, 'col': 4})
        self.assertEqual(status, 200)
        self.assertEqual(res['state']['status'], 'playing')
        self.assertNotEqual(res['state']['board']['compact'][4][4], '?')

        # Switch to medium and custom square boards
        status, res = _post_json(f'{self.base}/api/action', {'type': 'difficulty', 'mode': 'm'})
        self.assertEqual(status, 200)
        self.assertEqual((res['state']['rows'], res['state']['cols'], res['state']['mine_number']), (16, 16, 40))

        status, res = _post_json(f'{self.base}/api/action', {'type': 'difficulty', 'mode': 'c', 'size': 12, 'mines': 20})
        self.assertEqual(status, 200)
        self.assertEqual((res['state']['rows'], res['state']['cols'], res['state']['mine_number']), (12, 12, 20))

        # Invalid difficulty returns 400 without corrupting current board
        status, err = _post_json(f'{self.base}/api/action', {'type': 'difficulty', 'mode': 'c', 'size': 3, 'mines': 1})
        self.assertEqual(status, 400)
        self.assertFalse(err['ok'])
        self.assertEqual(self.game.size, 12)

        # Toggle auto_flag via API
        status, res = _post_json(f'{self.base}/api/action', {'type': 'auto_flag', 'enabled': True})
        self.assertEqual(status, 200)
        self.assertTrue(res['state']['auto_flag'])
        self.assertIn('easy_auto', res['state']['leaderboard'])
        self.assertIn('medium_auto', res['state']['leaderboard'])
        status, res = _post_json(f'{self.base}/api/action', {'type': 'auto_flag', 'enabled': False})
        self.assertEqual(status, 200)
        self.assertFalse(res['state']['auto_flag'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
