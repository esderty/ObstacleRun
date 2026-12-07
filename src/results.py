"""Оценка прохождения и локальное сохранение личных рекордов."""

import json
from dataclasses import dataclass
from enum import IntEnum
from math import isfinite
from pathlib import Path

from src import settings
from src.progress import RunProgress
from src.storage import write_json


class Medal(IntEnum):
    BRONZE = 1
    SILVER = 2
    GOLD = 3

    @property
    def label(self) -> str:
        return ("Бронза", "Серебро", "Золото")[self - 1]


def grade_run(progress: RunProgress) -> Medal:
    for medal in (Medal.GOLD, Medal.SILVER):
        time, coins, falls, hits = settings.MEDAL_TARGETS[medal.name.lower()]
        if (progress.elapsed <= time and progress.coins >= coins
                and progress.falls <= falls and progress.hits <= hits):
            return medal
    return Medal.BRONZE


@dataclass(frozen=True)
class Records:
    best_time: float | None = None
    most_coins: int = 0
    best_medal: Medal | None = None
    completions: int = 0


@dataclass(frozen=True)
class FinishResult:
    medal: Medal
    best_time: float
    new_record: bool
    saved: bool


class RecordStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Records:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                return Records()
            best = data["best_time"]
            coins = data["most_coins"]
            completions = data["completions"]
            stored_medal = data["best_medal"]
            if (best is None and stored_medal is None
                    and coins == completions == 0):
                return Records()
            medal = Medal[stored_medal.upper()]
            if (type(best) not in (int, float) or not isfinite(best)
                    or best <= 0 or type(coins) is not int or coins < 0
                    or type(completions) is not int or completions < 1):
                return Records()
            return Records(float(best), coins, medal, completions)
        except (OSError, ValueError, KeyError, TypeError, AttributeError,
                OverflowError, RecursionError):
            return Records()

    def record(
        self, progress: RunProgress, previous: Records,
    ) -> tuple[Records, FinishResult]:
        medal = grade_run(progress)
        best_time = previous.best_time
        new_record = best_time is None or progress.elapsed < best_time
        if new_record:
            best_time = progress.elapsed
        records = Records(
            best_time,
            max(previous.most_coins, progress.coins),
            max(previous.best_medal or Medal.BRONZE, medal),
            previous.completions + 1,
        )
        saved = self._save(records)
        return records, FinishResult(medal, best_time, new_record, saved)

    def _save(self, records: Records) -> bool:
        medal = records.best_medal
        return write_json(self.path, {
            "version": 1,
            "best_time": records.best_time,
            "most_coins": records.most_coins,
            "best_medal": medal.name.lower() if medal is not None else None,
            "completions": records.completions,
        })

    def clear(self) -> bool:
        return self._save(Records())
