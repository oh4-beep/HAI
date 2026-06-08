import random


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
        print(f"\nScore — You: {you}  Computer: {comp}")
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
    print(f"\nFinal — You: {you}  Computer: {comp}. Bye!")


if __name__ == "__main__":
    main()
