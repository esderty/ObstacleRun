"""Оценка прохождения и локальное сохранение личных рекордов."""

import json
from dataclasses import dataclass, replace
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


@dataclass(frozen=True)
class MedalCheck:
    field: str
    limit: float | int
    remaining: float | int

    @property
    def met(self) -> bool:
        return self.remaining <= 0


def medal_checks(progress: RunProgress, medal: Medal, targets) -> tuple[MedalCheck, ...]:
    time, coins, falls, hits = targets[medal.name.lower()]
    return (
        MedalCheck("elapsed", time, progress.elapsed - time),
        MedalCheck("coins", coins, coins - progress.coins),
        MedalCheck("falls", falls, progress.falls - falls),
        MedalCheck("hits", hits, progress.hits - hits),
    )


def grade_run(progress: RunProgress, targets=None) -> Medal:
    targets = targets or settings.MEDAL_TARGETS
    for medal in (Medal.GOLD, Medal.SILVER):
        if all(check.met for check in medal_checks(progress, medal, targets)):
            return medal
    return Medal.BRONZE


@dataclass(frozen=True)
class Records:
    best_time: float | None = None
    most_coins: int = 0
    best_medal: Medal | None = None
    completions: int = 0

    @classmethod
    def from_json(cls, data) -> "Records":
        best, coins = data["best_time"], data["most_coins"]
        medal, completions = data["best_medal"], data["completions"]
        if best is None and medal is None and coins == completions == 0:
            return cls()
        if (type(best) not in (int, float) or not isfinite(best) or best <= 0
                or type(coins) is not int or coins < 0
                or type(completions) is not int or completions < 1):
            raise ValueError("Некорректный результат")
        return cls(float(best), coins, Medal[medal.upper()], completions)

    def to_json(self) -> dict:
        return {
            "best_time": self.best_time,
            "most_coins": self.most_coins,
            "best_medal": self.best_medal.name.lower() if self.best_medal else None,
            "completions": self.completions,
        }


@dataclass(frozen=True)
class FinishResult:
    medal: Medal
    best_time: float
    new_record: bool
    saved: bool = False


def evaluate_run(progress, previous, targets=None):
    medal = grade_run(progress, targets)
    best = previous.best_time
    new_record = best is None or progress.elapsed < best
    if new_record:
        best = progress.elapsed
    records = Records(best, max(previous.most_coins, progress.coins),
                      max(previous.best_medal or Medal.BRONZE, medal),
                      previous.completions + 1)
    return records, FinishResult(medal, best, new_record)


class RecordStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Records:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                return Records()
            return Records.from_json(data)
        except (OSError, ValueError, KeyError, TypeError, AttributeError,
                OverflowError, RecursionError):
            return Records()

    def record(
        self, progress: RunProgress, previous: Records,
    ) -> tuple[Records, FinishResult]:
        records, result = evaluate_run(progress, previous)
        return records, replace(result, saved=self._save(records))

    def _save(self, records: Records) -> bool:
        return write_json(self.path, {"version": 1, **records.to_json()})

    def clear(self) -> bool:
        return self._save(Records())
