import random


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
