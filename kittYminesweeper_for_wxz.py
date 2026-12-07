"""猫猫扫雷：纯 Python 标准库本地 Web 服务端与核心扫雷引擎。"""

import argparse
from collections import deque
import csv
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import random
import sys
from tempfile import NamedTemporaryFile
import threading
from time import monotonic
from urllib.parse import parse_qs, urlparse
import webbrowser


ASSET_FILES = frozenset({'show.gif', 'bomb.gif', 'meow.gif', 'ljoy.gif'})


def _zero_grid(size):
    return [[0] * size for _ in range(size)]


class Minesweeper:
    """正方形扫雷核心引擎与持久化（单旗型：未标 / 旗帜，零第三方依赖）。"""

    PLAIN, FLAG = 0, 1

    def __init__(self, base_dir=None, mode='e', size=None, mine_number=None):
        if base_dir is None:
            base_dir = Path(__file__).resolve().parent if '__file__' in globals() else Path.cwd()
        self.base_dir = Path(base_dir).resolve()
        self.dashboard_path = self.base_dir / 'dashboard.html'
        self.honorrolleasy = self.base_dir / 'honor_roll_easy.txt'
        self.honorrollmedium = self.base_dir / 'honor_roll_medium.txt'
        self.honorrolleasy_auto = self.base_dir / 'honor_roll_easy_auto_flag.txt'
        self.honorrollmedium_auto = self.base_dir / 'honor_roll_medium_auto_flag.txt'
        self._lock = threading.RLock()

        self.mode = None
        self.size = 0
        self.mine_number = 0
        self.started = 0
        self.ended = 0
        self.win = 0
        self.hit_cell = None

        self.mine = []
        self.clue = []
        self.show = []
        self.flag = []

        self.elapsed_time = 0
        self.running = False
        self.start_time = None
        self.last_warning = None
        self.auto_flag = False
        self.used_auto_flag = False
        self.board_seq = 0

        self.set_difficulty(mode, size=size, mine_number=mine_number)

    def reset_board_state(self):
        with self._lock:
            self.mine = _zero_grid(self.size)
            self.clue = _zero_grid(self.size)
            self.show = _zero_grid(self.size)
            self.flag = _zero_grid(self.size)
            self.hit_cell = None

    def set_difficulty(self, mode='e', size=None, mine_number=None):
        raw = str(mode).strip().lower()
        if raw in ('e', 'easy', '简单'):
            next_mode, next_size, next_mines = 'e', 9, 10
        elif raw in ('m', 'medium', '中等'):
            next_mode, next_size, next_mines = 'm', 16, 40
        elif raw in ('c', 'custom', '自定义'):
            if size is None or mine_number is None:
                raise ValueError('自定义难度需要提供边长和雷数。')
            if isinstance(size, bool) or isinstance(mine_number, bool):
                raise ValueError('边长和雷数必须为整数。')
            try:
                next_size = int(size)
                next_mines = int(mine_number)
            except (TypeError, ValueError) as exc:
                raise ValueError('边长和雷数必须为整数。') from exc
            if not isinstance(size, int) and str(size).strip() != str(next_size):
                raise ValueError('边长必须为整数。')
            if not isinstance(mine_number, int) and str(mine_number).strip() != str(next_mines):
                raise ValueError('雷数必须为整数。')
            if next_size < 4:
                raise ValueError('为保证任意首击的九宫格安全，边长请输入至少4的整数。')
            max_mines = next_size ** 2 - 9
            if not 1 <= next_mines <= max_mines:
                raise ValueError(f'雷数请输入1到{max_mines}之间的整数，以保留首击安全区。')
            next_mode = 'c'
        else:
            raise ValueError('不支持的难度，可选 e（简单 9×9）、m（中等 16×16）、c（自定义正方形）。')

        with self._lock:
            self.mode = next_mode
            self.size = next_size
            self.mine_number = next_mines
            self.remake()

    def start(self, size=15, mine_number=40, x=0, y=0):
        if size <= 0 or not (0 <= x < size and 0 <= y < size) or mine_number < 0:
            raise ValueError('棋盘大小、雷数或首击位置无效。')
        safe = {
            (r, c)
            for r in range(max(0, x - 1), min(size, x + 2))
            for c in range(max(0, y - 1), min(size, y + 2))
        }
        candidates = [
            (r, c)
            for r in range(size)
            for c in range(size)
            if (r, c) not in safe
        ]
        if mine_number > len(candidates):
            raise ValueError('雷数过多，无法保证首次点击及周围八格安全。')
        with self._lock:
            self.size = size
            self.mine_number = mine_number
            self.mine = _zero_grid(size)
            self.clue = _zero_grid(size)
            for mr, mc in random.sample(candidates, mine_number):
                self.mine[mr][mc] = 1
                for nr in range(max(0, mr - 1), min(size, mr + 2)):
                    for nc in range(max(0, mc - 1), min(size, mc + 2)):
                        self.clue[nr][nc] += 1
            self.show = _zero_grid(size)

    def sweep(self, x=0, y=0):
        with self._lock:
            if self.ended or self.win or self.is_flagged(x, y) or self.show[x][y]:
                return 0
            if self.mine[x][y] != 0:
                return 1
            if self.clue[x][y] != 0:
                self.show[x][y] = 1
                return 0

            self.show[x][y] = 1
            pending = deque([(x, y)])
            while pending:
                cr, cc = pending.popleft()
                if self.clue[cr][cc] != 0:
                    continue
                for nr, nc in self._neighbors(cr, cc):
                    if not self.show[nr][nc] and self.flag[nr][nc] != self.FLAG:
                        self.show[nr][nc] = 1
                        if self.clue[nr][nc] == 0:
                            pending.append((nr, nc))
            return 0

    def _validate_coord(self, row, col):
        if isinstance(row, bool) or isinstance(col, bool) or not isinstance(row, int) or not isinstance(col, int):
            raise TypeError('行、列必须为整数。')
        if not (0 <= row < self.size and 0 <= col < self.size):
            raise IndexError('行、列超出棋盘范围。')
        return row, col

    def _refresh_elapsed_time(self):
        if self.start_time is None:
            return self.elapsed_time
        self.elapsed_time = max(0, int((monotonic() - self.start_time) * 1000))
        return self.elapsed_time

    def stop_timer(self):
        with self._lock:
            if self.running:
                self._refresh_elapsed_time()
            self.running = False

    def is_flagged(self, x, y):
        return self.flag[x][y] == self.FLAG

    def _neighbors(self, x, y):
        return [
            (r, c)
            for r in range(max(0, x - 1), min(self.size, x + 2))
            for c in range(max(0, y - 1), min(self.size, y + 2))
            if (r, c) != (x, y)
        ]

    def _apply_auto_flag(self):
        """对周围未开格数恰好等于数字的已开格，自动为全部未开邻格标雷。"""
        if not self.started or self.ended or self.win:
            return 0
        count = 0
        for r in range(self.size):
            for c in range(self.size):
                clue = self.clue[r][c]
                if not self.show[r][c] or clue <= 0:
                    continue
                unopened = [(nr, nc) for nr, nc in self._neighbors(r, c) if not self.show[nr][nc]]
                if len(unopened) == clue:
                    for nr, nc in unopened:
                        if self.flag[nr][nc] == self.PLAIN:
                            self.flag[nr][nc] = self.FLAG
                            count += 1
        return count

    def set_auto_flag(self, enabled):
        if type(enabled) is not bool:
            raise TypeError('enabled 必须为布尔值。')
        with self._lock:
            self.auto_flag = enabled
            flagged = 0
            if not self.started:
                self.used_auto_flag = enabled
            elif enabled and not self.ended and not self.win:
                self.used_auto_flag = True
                flagged = self._apply_auto_flag()
                if flagged > 0:
                    self.board_seq += 1
            return flagged

    def _finalize_reveal(self, x, y, hit_mine):
        for r in range(self.size):
            for c in range(self.size):
                if self.show[r][c]:
                    self.flag[r][c] = self.PLAIN
        if hit_mine:
            self.ended = 1
            self.hit_cell = (x, y)
            self.stop_timer()
            self.board_seq += 1
            return
        won = all(
            self.show[r][c] or self.mine[r][c]
            for r in range(self.size)
            for c in range(self.size)
        )
        if won:
            self.win = 1
            self.stop_timer()
            for r in range(self.size):
                for c in range(self.size):
                    if self.mine[r][c]:
                        self.flag[r][c] = self.FLAG
            self.save_score()
            self.board_seq += 1
            return
        if self.auto_flag:
            self._apply_auto_flag()
        self.board_seq += 1

    def open_cell(self, x, y):
        """左键点击：翻开未标旗暗格；若点击已翻开数字且周围旗数相符则连开。"""
        with self._lock:
            x, y = self._validate_coord(x, y)
            if self.ended or self.win:
                return
            if self.show[x][y]:
                if self.started and self.clue[x][y] > 0:
                    self._chord(x, y)
                return
            if self.is_flagged(x, y):
                return
            if not self.started:
                self.start(self.size, self.mine_number, x, y)
                self.started = 1
                self.used_auto_flag = bool(self.auto_flag)
                self.elapsed_time = 0
                self.start_time = monotonic()
                self.running = True
            hit = self.sweep(x, y)
            self._finalize_reveal(x, y, bool(hit))

    def _chord(self, x, y):
        neighbors = self._neighbors(x, y)
        if sum(self.flag[r][c] == self.FLAG for r, c in neighbors) != self.clue[x][y]:
            return
        for r, c in neighbors:
            if self.ended or self.win:
                break
            if not self.is_flagged(r, c) and not self.show[r][c]:
                hit = self.sweep(r, c)
                self._finalize_reveal(r, c, bool(hit))

    def toggle_flag(self, x, y, enabled=None):
        """右键点击或标旗模式：仅在 未标 / 旗帜 间切换；点击已开数字时执行连开。"""
        with self._lock:
            x, y = self._validate_coord(x, y)
            if self.ended or self.win:
                return
            if self.show[x][y]:
                if enabled is None and self.started and self.clue[x][y] > 0:
                    self._chord(x, y)
                return
            next_state = (self.FLAG if enabled else self.PLAIN) if enabled is not None else (
                self.PLAIN if self.flag[x][y] == self.FLAG else self.FLAG
            )
            if self.flag[x][y] != next_state:
                self.flag[x][y] = next_state
                self.board_seq += 1

    def remake(self):
        with self._lock:
            self.stop_timer()
            self.started = self.ended = self.win = 0
            self.used_auto_flag = bool(self.auto_flag)
            self.elapsed_time = 0
            self.start_time = None
            self.last_warning = None
            self.reset_board_state()
            self.board_seq += 1

    def _score_file(self, mode, auto_flag=False):
        if mode == 'e':
            return Path(self.honorrolleasy_auto if auto_flag else self.honorrolleasy)
        if mode == 'm':
            return Path(self.honorrollmedium_auto if auto_flag else self.honorrollmedium)
        return None

    @staticmethod
    def _parse_score_rows(path):
        """严格读取并校验成绩 CSV；异常直接抛出，调用方据此保留原文件。"""
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            rows = list(csv.reader(handle))
        if not rows or rows[0] != ['time', 'date']:
            raise ValueError('成绩文件必须包含 time,date 两列，原文件已保留。')
        parsed = []
        for row in rows[1:]:
            if len(row) != 2:
                raise ValueError('成绩文件行格式异常，原文件已保留。')
            val = float(row[0])
            if not (math.isfinite(val) and val >= 0):
                raise ValueError('成绩时间必须为有限的非负数，原文件已保留。')
            parsed.append((val, row[0].strip(), row[1]))
        return parsed

    def _read_leaderboard_file(self, path):
        if not path.exists():
            return [], None
        try:
            parsed = self._parse_score_rows(path)
            parsed.sort(key=lambda item: item[0])
            records = [
                {'time': round(item[0], 3), 'date': item[2]}
                for item in parsed[:10]
            ]
            return records, None
        except (OSError, UnicodeDecodeError, ValueError, csv.Error) as exc:
            return [], f'{path.name} 读取异常：{exc}'

    def get_leaderboard(self):
        with self._lock:
            easy, easy_err = self._read_leaderboard_file(self._score_file('e', False))
            medium, med_err = self._read_leaderboard_file(self._score_file('m', False))
            easy_auto, easy_auto_err = self._read_leaderboard_file(self._score_file('e', True))
            medium_auto, med_auto_err = self._read_leaderboard_file(self._score_file('m', True))
            errors = [msg for msg in (easy_err, med_err, easy_auto_err, med_auto_err) if msg]
            return {
                'easy': easy,
                'medium': medium,
                'easy_auto': easy_auto,
                'medium_auto': medium_auto,
                'error': '；'.join(errors) if errors else None,
            }

    def save_score(self):
        file = self._score_file(self.mode, self.used_auto_flag)
        if file is None:
            return
        new_val = self.elapsed_time / 1000
        new_row = (new_val, str(new_val), datetime.now().strftime('%Y-%m-%d %H:%M'))
        temporary = None
        try:
            existing = self._parse_score_rows(file) if file.exists() else []
            combined = existing + [new_row]
            combined.sort(key=lambda item: item[0])
            # Replace only after a complete write; a failed write must not truncate history.
            with NamedTemporaryFile(
                mode='w',
                encoding='utf-8',
                newline='',
                dir=file.parent,
                prefix=file.name + '.',
                suffix='.tmp',
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                writer = csv.writer(handle, lineterminator='\n')
                writer.writerow(['time', 'date'])
                for _, raw_time, date_str in combined[:10]:
                    writer.writerow([raw_time, date_str])
            temporary.replace(file)
            self.last_warning = None
        except (OSError, UnicodeDecodeError, ValueError, TypeError, csv.Error) as exc:
            self.last_warning = f'游戏已获胜，但成绩保存失败：{exc}'
            print(self.last_warning, file=sys.stderr)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def board_status(self):
        if self.win:
            return 'won'
        if self.ended:
            return 'lost'
        if self.started:
            return 'playing'
        return 'ready'

    def compact_rows(self):
        rows = []
        for r in range(self.size):
            chars = []
            for c in range(self.size):
                if self.show[r][c]:
                    chars.append(str(int(self.clue[r][c])))
                elif self.ended:
                    if self.flag[r][c] == self.FLAG:
                        chars.append('F' if self.mine[r][c] else '!')
                    elif self.mine[r][c]:
                        chars.append('*')
                    else:
                        chars.append('?')
                else:
                    chars.append('F' if self.flag[r][c] == self.FLAG else '?')
            rows.append(''.join(chars))
        return rows

    def get_state(self, since=None):
        with self._lock:
            elapsed_ms = self._refresh_elapsed_time() if self.running else self.elapsed_time
            flags_count = sum(1 for r in range(self.size) for c in range(self.size) if self.flag[r][c] == self.FLAG)
            status = self.board_status()
            kitty = 'bomb' if self.ended else 'ljoy' if self.win else 'show'
            payload = {
                'mode': self.mode,
                'status': status,
                'rows': self.size,
                'cols': self.size,
                'mine_number': self.mine_number,
                'flags_count': flags_count,
                'mines_remaining': self.mine_number - flags_count,
                'elapsed_ms': elapsed_ms,
                'running': self.running,
                'kitty': kitty,
                'auto_flag': self.auto_flag,
                'used_auto_flag': self.used_auto_flag,
                'warning': self.last_warning,
                'board_seq': self.board_seq,
                'leaderboard': self.get_leaderboard(),
            }
            if since is None or since != self.board_seq:
                payload['board'] = {
                    'rows': self.size,
                    'cols': self.size,
                    'status': status,
                    'compact': self.compact_rows(),
                    'hit_cell': list(self.hit_cell) if self.hit_cell is not None else None,
                }
            return payload

    def handle_action(self, payload):
        if not isinstance(payload, dict):
            raise ValueError('请求体必须为 JSON 对象。')
        kind = payload.get('type')
        if not kind:
            raise ValueError('缺少 type 参数。')

        notice = None
        if kind == 'open':
            self.open_cell(int(payload['row']), int(payload['col']))
        elif kind == 'flag':
            enabled = payload.get('enabled')
            if enabled is not None:
                enabled = bool(enabled)
            self.toggle_flag(int(payload['row']), int(payload['col']), enabled=enabled)
        elif kind == 'chord':
            with self._lock:
                row, col = self._validate_coord(int(payload['row']), int(payload['col']))
                if self.started and not self.ended and not self.win and self.show[row][col]:
                    self._chord(row, col)
        elif kind == 'restart':
            self.remake()
            notice = '已重新开始本局'
        elif kind == 'difficulty':
            self.set_difficulty(
                payload.get('mode', 'e'),
                size=payload.get('size'),
                mine_number=payload.get('mines'),
            )
            label = {'e': '简单 (9×9)', 'm': '中等 (16×16)'}.get(
                self.mode, f'自定义 ({self.size}×{self.size}, {self.mine_number}雷)'
            )
            notice = f'已切换难度：{label}'
        elif kind == 'auto_flag':
            enabled = bool(payload.get('enabled', True))
            flagged = self.set_auto_flag(enabled)
            notice = f"自动标雷已{'开启' if enabled else '关闭'}" + (f'（已标 {flagged} 雷）' if flagged else '')
        elif kind == 'clear_warning':
            with self._lock:
                self.last_warning = None
        else:
            raise ValueError(f'未知指令：{kind}')

        state = self.get_state()
        result = {'ok': True, 'state': state}
        if notice:
            result['message'] = notice
        return result


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_handler(game):
    class MinesweeperHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _send_bytes(self, status, content_type, data, cache_control='no-store'):
            try:
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Cache-Control', cache_control)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in ('/', '/index.html'):
                if not game.dashboard_path.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': '缺少 dashboard.html'})
                    return
                self._send_bytes(HTTPStatus.OK, 'text/html; charset=utf-8', game.dashboard_path.read_bytes())
                return
            if parsed.path.startswith('/assets/'):
                name = parsed.path[len('/assets/'):]
                if name not in ASSET_FILES:
                    self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'Not Found'})
                    return
                asset_path = game.base_dir / name
                if not asset_path.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'Asset Not Found'})
                    return
                self._send_bytes(HTTPStatus.OK, 'image/gif', asset_path.read_bytes(), cache_control='public, max-age=3600')
                return
            if parsed.path == '/health':
                self._send_json(HTTPStatus.OK, {'ok': True})
                return
            if parsed.path == '/api/state':
                qs = parse_qs(parsed.query)
                since = None
                if 'since' in qs and qs['since']:
                    try:
                        since = int(qs['since'][0])
                    except ValueError:
                        since = None
                self._send_json(HTTPStatus.OK, game.get_state(since=since))
                return
            self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'Not Found'})

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != '/api/action':
                self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'Not Found'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b'{}'
            try:
                payload = json.loads(raw.decode('utf-8')) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {'ok': False, 'error': '请求 JSON 格式错误'})
                return
            try:
                result = game.handle_action(payload)
                self._send_json(HTTPStatus.OK, result)
            except (ValueError, TypeError, IndexError, KeyError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {'ok': False, 'error': str(exc)})

    return MinesweeperHandler


def start_web_server(game, host='127.0.0.1', port=8788):
    try:
        server = _ReusableThreadingHTTPServer((host, port), _make_handler(game))
    except OSError:
        if port == 0:
            raise
        server = _ReusableThreadingHTTPServer((host, 0), _make_handler(game))
    thread = threading.Thread(target=server.serve_forever, name='kitty-minesweeper-web', daemon=True)
    thread.start()
    return server


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description='kittY 扫雷本地 Web 服务')
    parser.add_argument('--mode', default='e', help='初始难度：e（简单 9×9）、m（中等 16×16）、c（自定义正方形）')
    parser.add_argument('--size', type=int, default=None, help='自定义正方形棋盘边长（>= 4）')
    parser.add_argument('--mines', type=int, default=None, help='自定义棋盘雷数')
    parser.add_argument('--host', default='127.0.0.1', help='监听地址（默认 127.0.0.1）')
    parser.add_argument('--port', type=int, default=8788, help='监听端口（默认 8788，被占用时自动分配）')
    parser.add_argument('--no-browser', action='store_true', help='启动后不自动打开浏览器')
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    game = Minesweeper(mode=args.mode, size=args.size, mine_number=args.mines)
    server = start_web_server(game, host=args.host, port=args.port)
    url = f'http://{args.host}:{server.server_port}/'
    print(f'kittY 扫雷已启动：{url}')
    print('在浏览器中游玩；按 Ctrl+C 或关闭本窗口停止服务。')
    if not args.no_browser:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print('\n正在停止服务…')
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
