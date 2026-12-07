from datetime import datetime
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd
import tkinter as tk
from tkinter import messagebox


class Minesweeper:
    # Unrevealed-cell markings: plain, confirmed flag, tentative flag, highlight.
    PLAIN, BLUE_FLAG, YELLOW_FLAG, YELLOW_MARK = range(4)

    def __init__(self, base_dir=None):
        if base_dir is None:
            base_dir = Path(__file__).resolve().parent if '__file__' in globals() else Path.cwd()
        self.base_dir = Path(base_dir).resolve()
        self.root = tk.Tk()
        self.root.title('kittY 扫雷')
        self.show_gif = tk.PhotoImage(file=str(self.base_dir / 'show.gif'))
        self.bomb_gif = tk.PhotoImage(file=str(self.base_dir / 'bomb.gif'))
        self.meow_gif = tk.PhotoImage(file=str(self.base_dir / 'meow.gif'))
        self.ljoy_gif = tk.PhotoImage(file=str(self.base_dir / 'ljoy.gif'))
        self.honorrolleasy = self.base_dir / 'honor_roll_easy.txt'
        self.honorrollmedium = self.base_dir / 'honor_roll_medium.txt'
        self.mode = None
        self.started = 0
        self.ended = 0
        self.win = 0
        self.size = 0
        self.mine_number = 0
        self.seek = None
        self.mine = None
        self.clue = None
        self.zero = None
        self.show = None
        self.buttons = []
        self.flag0 = None
        self.flag = None
        self.kittY = None
        self.counter = None
        self.timer = None
        self.elapsed_time = 0
        self.running = False
        self.start_time = None
        self._timer_id = None
        self.root.protocol('WM_DELETE_WINDOW', self.close)

    def reset_board_state(self):
        self.seek = np.eye(self.size, dtype=int)
        if self.size > 1:
            self.seek += np.eye(self.size, k=1, dtype=int)
            self.seek += np.eye(self.size, k=-1, dtype=int)
        self.mine = np.zeros((self.size, self.size), dtype=int)
        self.clue = np.zeros_like(self.mine)
        self.zero = np.ones_like(self.mine)
        self.show = np.zeros_like(self.mine)
        self.flag0 = np.zeros_like(self.mine)
        self.flag = self.flag0.copy()

    def start(self, size=15, mine_number=40, x=0, y=0):
        if size <= 0 or not (0 <= x < size and 0 <= y < size) or mine_number < 0:
            raise ValueError('棋盘大小、雷数或首击位置无效。')
        safe = np.zeros((size, size), dtype=bool)
        safe[max(0, x - 1):x + 2, max(0, y - 1):y + 2] = True
        candidates = np.flatnonzero(~safe.ravel())
        if mine_number > len(candidates):
            raise ValueError('雷数过多，无法保证首次点击及周围八格安全。')
        # Direct sampling guarantees termination, including on dense custom boards.
        self.size = size
        self.mine_number = mine_number
        self.seek = np.eye(size, dtype=int)
        if size > 1:
            self.seek += np.eye(size, k=1, dtype=int) + np.eye(size, k=-1, dtype=int)
        self.mine = np.zeros((size, size), dtype=int)
        mine_list = np.random.choice(candidates, size=mine_number, replace=False)
        self.mine.ravel()[mine_list] = 1
        self.clue = self.seek @ self.mine @ self.seek
        self.zero = 1 - np.sign(self.clue)
        self.show = np.zeros_like(self.mine)
        # Flags placed before the first reveal belong to this game and are retained.

    def sweep(self, x=0, y=0):
        if self.ended or self.win or self.is_flagged(x, y) or self.show[x, y]:
            return 0
        if self.mine[x, y] != 0:
            return 1
        if self.clue[x, y] != 0:
            self.show[x, y] = 1
            return 0

        showadd = np.zeros_like(self.show)
        showadd[x, y] = 1
        while True:
            temp = np.sign(self.seek @ (showadd * self.zero) @ self.seek)
            temp[np.isin(self.flag, (self.BLUE_FLAG, self.YELLOW_FLAG))] = 0
            temp = np.maximum(temp, showadd)
            if np.array_equal(temp, showadd):
                break
            showadd = temp
        self.show = np.maximum(self.show, temp)
        return 0

    def main(self):
        self.mode = input('Easy:e, Medium:m, User-defined:(any key): ').strip().lower()
        if self.mode == 'e':
            self.size, self.mine_number = 9, 10
        elif self.mode == 'm':
            self.size, self.mine_number = 16, 40
        else:
            while True:
                try:
                    self.size = int(input('size (integer >= 4): '))
                    if self.size < 4:
                        raise ValueError
                except ValueError:
                    print('为保证任意首击的九宫格安全，边长请输入至少4的整数。')
                    continue
                break
            max_mines = self.size ** 2 - 9
            while True:
                try:
                    self.mine_number = int(input(f'mine number (1-{max_mines}): '))
                    if not 1 <= self.mine_number <= max_mines:
                        raise ValueError
                except ValueError:
                    print(f'雷数请输入1到{max_mines}之间的整数，以保留首击安全区。')
                    continue
                break

        self.reset_board_state()
        for i in range(self.size):
            row_buttons = []
            for j in range(self.size):
                button = tk.Button(self.root, bg='white', width=3, height=1)
                button.bind('<ButtonPress-1>', lambda event: self.meowgif())
                button.bind('<ButtonPress-3>', lambda event: self.meowgif())
                button.grid(row=i + 1, column=j)
                row_buttons.append(button)
            self.buttons.append(row_buttons)

        self.counter = tk.Label(self.root, text=f'0/{self.mine_number}')
        self.counter.grid(row=0, column=0, columnspan=2)
        self.timer = tk.Label(self.root, text='00:00.0')
        self.timer.grid(row=0, column=max(self.size - 2, 4), columnspan=2)
        self.kittY = tk.Button(self.root, image=self.show_gif, command=self.remake)
        self.kittY.image = self.show_gif
        self.kittY.bind('<ButtonPress-1>', lambda event: self.meowgif())
        self.kittY.bind('<Leave>', lambda event: self.showgif())
        self.kittY.grid(row=0, column=2, columnspan=max(self.size - 4, 2))
        self.root.bind('<ButtonRelease-1>', self.release1)
        self.root.bind('<ButtonRelease-3>', self.release3)
        self.root.mainloop()

    def _refresh_elapsed_time(self):
        self.elapsed_time = max(0, int((monotonic() - self.start_time) * 1000))
        minutes = self.elapsed_time // 60000
        seconds = ((self.elapsed_time % 60000) // 100) / 10
        self.timer.config(text=f'{minutes:02d}:{seconds:04.1f}')

    def update_time(self):
        self._timer_id = None
        if self.running:
            self._refresh_elapsed_time()
            self._timer_id = self.root.after(100, self.update_time)

    def stop_timer(self):
        if self.running:
            self._refresh_elapsed_time()
        self.running = False
        if self._timer_id is not None:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None

    def close(self):
        self.stop_timer()
        self.root.destroy()

    def is_mouse_over_button(self, button, x_root, y_root):
        x1, y1 = button.winfo_rootx(), button.winfo_rooty()
        return (x1 <= x_root < x1 + button.winfo_width()
                and y1 <= y_root < y1 + button.winfo_height())

    def release1(self, event):
        for x in range(self.size):
            for y in range(self.size):
                if self.is_mouse_over_button(self.buttons[x][y], event.x_root, event.y_root):
                    self.sweep_buttons(x, y)
                    return
        self.showgif()

    def release3(self, event):
        for x in range(self.size):
            for y in range(self.size):
                if self.is_mouse_over_button(self.buttons[x][y], event.x_root, event.y_root):
                    self.flag_buttons(x, y)
                    return
        self.showgif()

    def sweep_buttons(self, x, y):
        if self.ended or self.win or self.is_flagged(x, y) or self.show[x, y]:
            self.showgif()
            return
        if not self.started:
            self.start(self.size, self.mine_number, x, y)
            self.started = 1
            self.elapsed_time = 0
            self.start_time = monotonic()
            self.running = True
            self.update_time()
        end = self.sweep(x, y)
        for m in range(self.size):
            for n in range(self.size):
                if self.show[m, n]:
                    self.flag[m, n] = self.PLAIN
                    text = int(self.clue[m, n]) if self.clue[m, n] else ''
                    self.buttons[m][n].config(bg='pink', text=text)
        self.update_flag_counter()
        if end:
            self.ended = 1
            self.stop_timer()
            self.bombgif()
            for m in range(self.size):
                for n in range(self.size):
                    if self.mine[m, n]:
                        self.buttons[m][n].config(text='💣', bg='navy', fg='white')
            self.buttons[x][y].config(bg='darkred')
            return
        if np.all((self.show > 0) | (self.mine > 0)):
            self.win = 1
            self.stop_timer()
            self.ljoygif()
            for m in range(self.size):
                for n in range(self.size):
                    if self.mine[m, n]:
                        self.buttons[m][n].config(text='⚑', bg='gold', fg='white')
            self.counter.config(text=f'{self.mine_number}/{self.mine_number}')
            self.save_score()
        else:
            self.showgif()

    def save_score(self):
        if self.mode not in ('e', 'm'):
            return
        file = Path(self.honorrolleasy if self.mode == 'e' else self.honorrollmedium)
        new_df = pd.DataFrame([[self.elapsed_time / 1000, datetime.now().strftime('%Y-%m-%d %H:%M')]],
                              columns=['time', 'date'])
        try:
            df = pd.read_csv(file) if file.exists() else new_df.iloc[:0]
            df = pd.concat([df, new_df], ignore_index=True)
            df.sort_values(by='time').head(10).to_csv(file, index=False)
        except (OSError, ValueError, KeyError, pd.errors.ParserError) as exc:
            messagebox.showwarning('成绩未保存', f'游戏已获胜，但成绩保存失败：{exc}', parent=self.root)

    def is_flagged(self, x, y):
        return self.flag[x, y] in (self.BLUE_FLAG, self.YELLOW_FLAG)

    def update_flag_counter(self):
        confirmed = np.count_nonzero(self.flag == self.BLUE_FLAG)
        self.counter.config(text=f'{confirmed}/{self.mine_number}')

    def flag_buttons(self, x, y):
        if self.ended or self.win:
            return
        self.showgif()
        if not self.show[x, y]:
            state = (int(self.flag[x, y]) + 1) % 4
            self.flag[x, y] = state
            text = '⚑' if self.is_flagged(x, y) else ''
            color = {self.PLAIN: 'white', self.BLUE_FLAG: 'skyblue',
                     self.YELLOW_FLAG: '#F4CF58', self.YELLOW_MARK: '#F4CF58'}[state]
            self.buttons[x][y].config(text=text, bg=color)
            self.update_flag_counter()
        elif self.started:
            neighbors = [(r, c)
                         for r in range(max(0, x - 1), min(self.size, x + 2))
                         for c in range(max(0, y - 1), min(self.size, y + 2))
                         if (r, c) != (x, y)]
            if sum(self.flag[r, c] == self.BLUE_FLAG for r, c in neighbors) == self.clue[x, y]:
                for r, c in neighbors:
                    if self.ended or self.win:
                        break
                    if not self.is_flagged(r, c) and not self.show[r, c]:
                        self.sweep_buttons(r, c)

    def remake(self):
        self.stop_timer()
        self.started = self.ended = self.win = 0
        self.elapsed_time = 0
        self.start_time = None
        self.reset_board_state()
        self.counter.config(text=f'0/{self.mine_number}')
        self.timer.config(text='00:00.0')
        for row in self.buttons:
            for button in row:
                button.config(text='', bg='white', fg='black')
        self.showgif()

    def meowgif(self):
        if not self.ended and not self.win:
            self.kittY.config(image=self.meow_gif)
            self.kittY.image = self.meow_gif

    def showgif(self):
        image = self.bomb_gif if self.ended else self.ljoy_gif if self.win else self.show_gif
        self.kittY.config(image=image)
        self.kittY.image = image

    def ljoygif(self):
        self.kittY.config(image=self.ljoy_gif)
        self.kittY.image = self.ljoy_gif

    def bombgif(self):
        self.kittY.config(image=self.bomb_gif)
        self.kittY.image = self.bomb_gif


if __name__ == '__main__':
    game = Minesweeper()
    game.main()
