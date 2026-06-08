"""High-quality curated scaffolds — Turbo path uses these for instant + AI polish."""

from __future__ import annotations

import re

RPS_TEMPLATE = '''import random


def get_choice(prompt: str) -> str:
    valid = {"rock", "paper", "scissors", "r", "p", "s"}
    aliases = {"r": "rock", "p": "paper", "s": "scissors"}
    while True:
        raw = input(prompt).strip().lower()
        if raw in valid:
            return aliases.get(raw, raw)
        print("Choose rock, paper, or scissors (r/p/s).")


def winner(player: str, computer: str) -> str:
    if player == computer:
        return "tie"
    wins = {("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")}
    return "player" if (player, computer) in wins else "computer"


def main() -> None:
    print("Rock · Paper · Scissors  (play against the computer)")
    you = comp = 0
    while True:
        print(f"\\nScore — You: {you}  Computer: {comp}")
        p = get_choice("Your move: ")
        c = random.choice(["rock", "paper", "scissors"])
        print(f"Computer picks: {c}")
        result = winner(p, c)
        if result == "tie":
            print("Tie!")
        elif result == "player":
            print("You win!")
            you += 1
        else:
            print("Computer wins!")
            comp += 1
        again = input("Play again? [y/n]: ").strip().lower()
        if again not in ("y", "yes"):
            break
    print(f"\\nFinal — You: {you}  Computer: {comp}. Bye!")


if __name__ == "__main__":
    main()
'''

TICTACTOE_TEMPLATE = '''import random


def print_board(board: list[list[str]]) -> None:
    for i, row in enumerate(board):
        print(" | ".join(row))
        if i < 2:
            print("-+-+-")
    print()


def winner(board: list[list[str]]) -> str | None:
    lines = [
        *[[board[r][c] for c in range(3)] for r in range(3)],
        *[[board[r][c] for r in range(3)] for c in range(3)],
        [board[i][i] for i in range(3)],
        [board[i][2 - i] for i in range(3)],
    ]
    for line in lines:
        if line[0] != " " and line[0] == line[1] == line[2]:
            return line[0]
    return None


def full(board: list[list[str]]) -> bool:
    return all(cell != " " for row in board for cell in row)


def player_move(board: list[list[str]]) -> None:
    while True:
        try:
            move = int(input("Your move (1-9): ")) - 1
            if 0 <= move < 9 and board[move // 3][move % 3] == " ":
                board[move // 3][move % 3] = "X"
                return
        except ValueError:
            pass
        print("Invalid. Pick an empty cell 1-9.")


def computer_move(board: list[list[str]]) -> None:
    empties = [i for i in range(9) if board[i // 3][i % 3] == " "]
    move = random.choice(empties)
    board[move // 3][move % 3] = "O"
    print(f"Computer plays: {move + 1}")


def main() -> None:
    print("Tic-Tac-Toe — You are X, computer is O")
    board = [[" " for _ in range(3)] for _ in range(3)]
    while True:
        print_board(board)
        player_move(board)
        w = winner(board)
        if w or full(board):
            break
        print_board(board)
        computer_move(board)
        w = winner(board)
        if w or full(board):
            break
    print_board(board)
    if w == "X":
        print("You win!")
    elif w == "O":
        print("Computer wins!")
    else:
        print("Draw!")


if __name__ == "__main__":
    main()
'''

GUESS_TEMPLATE = '''import random


def main() -> None:
    secret = random.randint(1, 100)
    attempts = 0
    print("Guess the number (1-100)!")
    while True:
        try:
            guess = int(input("Your guess: "))
        except ValueError:
            print("Enter a whole number.")
            continue
        attempts += 1
        if guess < secret:
            print("Too low!")
        elif guess > secret:
            print("Too high!")
        else:
            print(f"Correct! You got it in {attempts} tries.")
            break


if __name__ == "__main__":
    main()
'''

CALCULATOR_TEMPLATE = '''def calculate(a: float, op: str, b: float) -> float:
    ops = {"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else float("inf")}
    if op not in ops:
        raise ValueError(f"Unknown operator: {op}")
    return ops[op]


def main() -> None:
    print("Calculator — format: 5 + 3")
    while True:
        line = input("> ").strip()
        if line.lower() in ("quit", "exit", "q"):
            break
        parts = line.split()
        if len(parts) != 3:
            print("Use: number operator number")
            continue
        try:
            result = calculate(float(parts[0]), parts[1], float(parts[2]))
            print(result)
        except (ValueError, ZeroDivisionError) as exc:
            print(f"Error: {exc}")


if __name__ == "__main__":
    main()
'''

TODO_TEMPLATE = '''import customtkinter as ctk
from tkinter import messagebox


class TodoApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Todo List")
        self.geometry("420x520")
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.tasks: list[dict[str, object]] = []
        self.selected_index = -1
        self.task_buttons: list[ctk.CTkButton] = []
        self._build()

    def _build(self) -> None:
        self.entry = ctk.CTkEntry(self, placeholder_text="Add a task...", width=320)
        self.entry.pack(pady=(16, 8))
        self.entry.bind("<Return>", lambda _e: self.add_task())
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=4)
        ctk.CTkButton(row, text="Add", width=95, command=self.add_task).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Delete", width=95, command=self.delete_task).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Complete", width=100, command=self.complete_task).pack(side="left", padx=4)
        self.list_frame = ctk.CTkScrollableFrame(self, width=360, height=320, label_text="Tasks")
        self.list_frame.pack(pady=12, padx=16, fill="both", expand=True)
        self.status = ctk.CTkLabel(self, text="Click a task to select it.")
        self.status.pack(pady=(0, 12))

    def add_task(self) -> None:
        text = self.entry.get().strip()
        if not text:
            messagebox.showwarning("Todo", "Enter a task first.")
            return
        self.tasks.append({"text": text, "done": False})
        self.entry.delete(0, "end")
        self._refresh()

    def delete_task(self) -> None:
        if self.selected_index < 0:
            messagebox.showwarning("Todo", "Select a task first.")
            return
        del self.tasks[self.selected_index]
        self.selected_index = -1
        self._refresh()

    def complete_task(self) -> None:
        if self.selected_index < 0:
            messagebox.showwarning("Todo", "Select a task first.")
            return
        self.tasks[self.selected_index]["done"] = True
        self._refresh()

    def select(self, index: int) -> None:
        self.selected_index = index
        self._refresh()

    def _refresh(self) -> None:
        for btn in self.task_buttons:
            btn.destroy()
        self.task_buttons.clear()
        for i, task in enumerate(self.tasks):
            label = str(task["text"])
            if task["done"]:
                label = f"✓ {label}"
            color = "#2d6a4f" if i == self.selected_index else "#343638"
            btn = ctk.CTkButton(
                self.list_frame, text=label, anchor="w", fg_color=color,
                command=lambda idx=i: self.select(idx),
            )
            btn.pack(fill="x", pady=3)
            self.task_buttons.append(btn)
        if self.tasks and 0 <= self.selected_index < len(self.tasks):
            self.status.configure(text=f"Selected: {self.tasks[self.selected_index]['text']}")
        elif not self.tasks:
            self.selected_index = -1
            self.status.configure(text="No tasks yet.")


def main() -> None:
    TodoApp().mainloop()


if __name__ == "__main__":
    main()
'''

TEMPLATES: dict[str, str] = {
    "rps.py": RPS_TEMPLATE,
    "tictactoe.py": TICTACTOE_TEMPLATE,
    "guess.py": GUESS_TEMPLATE,
    "calculator.py": CALCULATOR_TEMPLATE,
    "todo.py": TODO_TEMPLATE,
}

PATTERNS: list[tuple[str, str]] = [
    (r"rock[\s-]*paper[\s-]*scissors|rps\b", "rps.py"),
    (r"tic[\s-]*tac[\s-]*toe|tictactoe", "tictactoe.py"),
    (r"guess\s*(the\s*)?number|number\s*guessing", "guess.py"),
    (r"calculator|calc\b|arithmetic", "calculator.py"),
    (r"todo\s*list|\btodo\b", "todo.py"),
]


def get_template(filename: str) -> str | None:
    return TEMPLATES.get(filename)


def match_template(description: str) -> str | None:
    text = description.lower()
    for pattern, fname in PATTERNS:
        if re.search(pattern, text):
            return fname
    return None
