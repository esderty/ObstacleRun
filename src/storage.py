"""Атомарная запись небольших локальных JSON-файлов."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_json(path: Path, data: dict) -> bool:
    temporary = None
    try:
        # Файл рядом с оригиналом можно заменить одной операцией.
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as file:
            temporary = Path(file.name)
            json.dump(data, file, indent=2, allow_nan=False)
            file.write("\n")
        temporary.replace(path)
        return True
    except (OSError, ValueError):
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
