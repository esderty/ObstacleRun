import sys
from pathlib import Path

from src.game import ObstacleRun


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test":
        from src.release_check import check_packaged_game

        check_packaged_game(Path(sys.argv[2]))
        return
    game = ObstacleRun()
    try:
        game.run()
    finally:
        game.destroy()


if __name__ == "__main__":
    main()
