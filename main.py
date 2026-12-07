from src.game import ObstacleRun


def main() -> None:
    game = ObstacleRun()
    try:
        game.run()
    finally:
        game.destroy()


if __name__ == "__main__":
    main()
