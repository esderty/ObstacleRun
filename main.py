import sys
from pathlib import Path

from src.game import ObstacleRun


def main() -> None:
    arguments = [value for value in sys.argv[1:] if value != "--safe-render"]
    safe_render = "--safe-render" in sys.argv[1:]
    if len(arguments) == 2 and arguments[0] == "--smoke-test":
        from src.release_check import check_packaged_game

        check_packaged_game(Path(arguments[1]), safe_render=safe_render)
        return
    game = ObstacleRun(safe_render=safe_render)
    try:
        game.run()
    finally:
        game.destroy()


if __name__ == "__main__":
    main()
