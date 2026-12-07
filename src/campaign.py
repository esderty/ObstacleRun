"""Описания биомов и уровней, порядок открытия и локальный профиль."""

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from src import settings
from src.results import RecordStore, Records, evaluate_run
from src.storage import write_json


@dataclass(frozen=True)
class Biome:
    id: str
    name: str
    levels: tuple[str, ...]
    style: dict


@dataclass(frozen=True)
class Course:
    id: str
    number: str
    name: str
    biome: str
    platforms: tuple
    moving: dict
    falling: tuple
    checkpoints: tuple
    beams: tuple
    pendulums: tuple
    pads: dict
    coins: tuple
    spawn: dict
    finish: dict
    medals: dict
    layout: str
    links: tuple = ()
    goals: tuple = ()
    returns: tuple = ()
    keys: tuple = ()
    mechanisms: dict = field(default_factory=dict)
    revision: int = 1
    landmarks: dict = field(default_factory=dict)
    tower: tuple = ()

    @property
    def record_key(self) -> str:
        return self.id if self.revision == 1 else f"{self.id}@{self.revision}"

    @classmethod
    def read(cls, path: Path) -> "Course":
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ("platforms", "coins", "links", "goals", "keys", "returns",
                    "falling", "checkpoints", "beams", "pendulums"):
            data[key] = tuple(tuple(row) if isinstance(row, list) else row
                              for row in data.get(key, ()))
        for key in ("moving", "pads"):
            data[key] = {int(index): opts
                         for index, opts in data.get(key, {}).items()}
        for key in ("beams", "pendulums"):
            data[key] = tuple((item,) if isinstance(item, int) else item
                              for item in data[key])
        course = cls(**data)
        course._validate()
        return course

    def _validate(self) -> None:
        objectives = self.goals + self.keys
        plates = self.mechanisms.get("plates", ())
        bridges = self.mechanisms.get("bridges", ())
        doors = self.mechanisms.get("doors", ())
        targets = {item["id"] for item in (*bridges, *doors)}
        refs = [*self.moving, *self.falling, *self.pads, *self.landmarks.values(),
                self.spawn["platform"],
                self.finish["platform"], *(row[0] for row in self.beams),
                *(row[0] for row in self.pendulums), *(row[0] for row in self.coins),
                *(row if isinstance(row, int) else row[0] for row in self.checkpoints),
                *(index for link in self.links for index in link),
                *(row[2] for row in objectives),
                *(row[key] for row in self.returns for key in (0, 3)),
                *(item["platform"] for item in (*plates, *bridges)),
                *(row[0] for row in self.mechanisms.get("hints", ()))]
        goals = {row[0] for row in objectives}
        controlled = {target for plate in plates for target in plate["targets"]}
        bridge_indices = {item["platform"] for item in bridges}
        if (type(self.revision) is not int or self.revision < 1
                or (self.tower and len(self.tower) != 3)
                or any(type(i) is not int or not 0 <= i < len(self.platforms) for i in refs)
                or any(len(row) != 5 or min(row[2:4]) <= 0 for row in self.platforms)
                or len(goals) != len(objectives)
                or not set(self.finish.get("requires", ())) <= goals
                or any(row[6] not in goals for row in self.returns)
                or len(targets) != len(bridges) + len(doors)
                or len(bridge_indices) != len(bridges)
                or bridge_indices.intersection((*self.moving, *self.falling))
                or self.spawn["platform"] in bridge_indices
                or any((row if isinstance(row, int) else row[0]) in bridge_indices
                       for row in self.checkpoints)
                or not controlled <= targets
                or any(not item["targets"] or
                       (item.get("duration") is not None and item["duration"] <= 0)
                       for item in plates)
                or any(not set(item.get("requires", ())) <= goals
                       or (item["id"] not in controlled and not item.get("requires"))
                       for item in (*bridges, *doors))
                or any(item["period"] <= item.get("warning", .65)
                       or min(item["speed"], item["range"], item.get("warning", .65)) <= 0
                       or not any(item["direction"])
                       for item in self.mechanisms.get("launchers", ()))
                or any(min(item["safe"], item["warning"], item["active"]) <= 0
                       for item in self.mechanisms.get("spikes", ()))):
            raise ValueError(f"Некорректная конфигурация уровня {self.id}")


class Catalog:
    def __init__(self, path: Path | None = None) -> None:
        path = path or settings.ASSET_DIRECTORY / "campaign"
        data = json.loads((path / "biomes.json").read_text(encoding="utf-8"))
        self.biomes = {
            entry["id"]: Biome(entry["id"], entry["name"],
                               tuple(entry["levels"]), entry.get("style", {}))
            for entry in data
        }
        self.courses = {}
        for biome in self.biomes.values():
            for key in biome.levels:
                course = Course.read(path / f"{key}.json")
                if key != course.id or biome.id != course.biome or key in self.courses:
                    raise ValueError(f"Уровень {key} указан в неверном биоме")
                self.courses[key] = course
        self.order = tuple(self.courses)
        self.first = self.order[0]

    def available(self, level: str, completed: set[str]) -> bool:
        course = self.courses.get(level)
        if course is None:
            return False
        if level in completed:
            return True
        biome = self.biomes[course.biome]
        index = biome.levels.index(level)
        if index:
            return biome.levels[index - 1] in completed
        earlier = tuple(self.biomes)
        index = earlier.index(biome.id)
        if not index:
            return True
        prior = self.biomes[earlier[index - 1]].levels
        return bool(prior) and set(prior) <= completed

    def next(self, level: str) -> str | None:
        biome = self.biomes[self.courses[level].biome]
        index = biome.levels.index(level) + 1
        if index < len(biome.levels):
            return biome.levels[index]
        worlds = tuple(self.biomes)
        index = worlds.index(biome.id) + 1
        following = self.biomes[worlds[index]].levels if index < len(worlds) else ()
        return following[0] if following else None


@dataclass
class CampaignProgress:
    records: dict[str, Records] = field(default_factory=dict)
    completed: set[str] = field(default_factory=set)


class CampaignStore:
    def __init__(self, path: Path, legacy: Path | None = None) -> None:
        self.path = path
        self.legacy = legacy
        self.writable = True

    def load(self) -> CampaignProgress:
        self.writable = True
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                raise ValueError("Неизвестный формат кампании")
            completed = data["completed"]
            if not isinstance(completed, list) or not all(
                isinstance(key, str) for key in completed
            ):
                raise ValueError("Неизвестный список прохождений")
            records = {key: Records.from_json(value)
                       for key, value in data["records"].items()}
            return CampaignProgress(records, set(completed) | {
                key.partition("@")[0] for key, record in records.items()
                if record.completions
            })
        except FileNotFoundError:
            return self._import_previous()
        except (OSError, ValueError, TypeError, KeyError, AttributeError,
                OverflowError, RecursionError):
            self.writable = False
            return CampaignProgress()

    def _import_previous(self) -> CampaignProgress:
        profile = CampaignProgress()
        if self.legacy is not None:
            old = RecordStore(self.legacy).load()
            if old.completions:
                # Трасса 1-1 и её условия совпадают с 0.8.0. Счётчики копируются.
                profile.records["islands-1"] = old
                profile.completed.add("islands-1")
                self.save(profile)
        return profile

    def record(self, profile, course, run):
        previous = profile.records.get(course.record_key, Records())
        records, result = evaluate_run(run, previous, course.medals)
        profile.records[course.record_key] = records
        profile.completed.add(course.id)
        return replace(result, saved=self.save(profile))

    def save(self, profile: CampaignProgress) -> bool:
        return self.writable and write_json(self.path, {
            "version": 1,
            "completed": sorted(profile.completed),
            "records": {key: value.to_json() for key, value in profile.records.items()},
        })
