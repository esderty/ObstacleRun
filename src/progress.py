"""Состояние одной попытки прохождения."""

from dataclasses import dataclass, field

from src import settings


@dataclass
class RunProgress:
    started: bool = False
    finished: bool = False
    elapsed: float = 0.0
    falls: int = 0
    hits: int = 0
    coins: int = 0
    checkpoints: set[int] = field(default_factory=set)
    last_checkpoint: int | None = None
    notice_remaining: float = 0.0

    def activate(self, checkpoint: int) -> bool:
        if checkpoint in self.checkpoints:
            return False
        self.checkpoints.add(checkpoint)
        self.last_checkpoint = checkpoint
        self.notice_remaining = settings.CHECKPOINT_NOTICE_TIME
        return True
