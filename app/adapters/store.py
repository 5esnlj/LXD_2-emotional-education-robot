"""Single-process JSON store for reviewed activity descriptions only."""

import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import UUID

SUMMARY = {
    "express": "마음과 바라는 점을 말하는 연습을 했다.",
    "observe": "다른 사람의 마음을 생각해 보았다.",
    "apology": "미안한 마음을 표현하는 연습을 했다.",
    "help": "도움을 요청하는 연습을 했다.",
}

# Shared even across multiple Store instances in the same process.
_file_lock = Lock()
_store_errors = (OSError, ValueError, RecursionError)


def _unique_object(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate JSON key")
    return obj


def _validate(data: dict) -> None:
    if not isinstance(data, dict) or data.keys() != {"schemaVersion", "records"}:
        raise ValueError("Invalid store fields")
    version = data["schemaVersion"]
    if (
        type(version) is not int
        or version != 1
        or not isinstance(data["records"], list)
    ):
        raise ValueError("Invalid version or records")

    ids = set()
    for record in data["records"]:
        if not isinstance(record, dict) or record.keys() != {
            "episodeId",
            "completedAt",
            "summary",
        }:
            raise ValueError("Invalid record fields")
        if not all(isinstance(v, str) for v in record.values()):
            raise ValueError("Expected strings")
        episode_id = UUID(record["episodeId"])
        if str(episode_id) != record["episodeId"].lower() or episode_id in ids:
            raise ValueError("Invalid or repeated episode ID")
        ids.add(episode_id)
        stamp = record["completedAt"]
        if not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)", stamp
        ):
            raise ValueError("Expected a UTC timestamp")
        datetime.fromisoformat(stamp)
        if record["summary"] not in SUMMARY.values():
            raise ValueError("Unreviewed summary")


class Store:
    def __init__(self, path: Path):
        self.path = path
        self._first_check = True

    def _read(self) -> dict:
        data = json.loads(
            self.path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
        _validate(data)
        return data

    def _write(self, data: dict, *, create: bool = False) -> None:
        name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, delete=False
            ) as temp:
                name = Path(temp.name)
                json.dump(data, temp, ensure_ascii=False, indent=2)
                temp.write("\n")
                temp.flush()
                os.fsync(temp.fileno())
            if create:
                # Atomic create-if-missing. Never overwrite a file at startup.
                os.link(name, self.path)
            else:
                os.replace(name, self.path)
        finally:
            if name is not None:
                name.unlink(missing_ok=True)

    def available(self) -> bool:
        with _file_lock:
            startup = self._first_check
            self._first_check = False
            try:
                if startup and not self.path.exists():
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self._write({"schemaVersion": 1, "records": []}, create=True)
                self._read()
                return True
            except _store_errors:
                return False

    def save(self, episode_id: UUID, code: str) -> str:
        if code not in SUMMARY or not isinstance(episode_id, UUID):
            return "skipped"
        with _file_lock:
            try:
                data = self._read()
                records = data["records"]
                if not any(UUID(item["episodeId"]) == episode_id for item in records):
                    records.append(
                        {
                            "episodeId": str(episode_id),
                            "completedAt": datetime.now(UTC)
                            .isoformat()
                            .replace("+00:00", "Z"),
                            "summary": SUMMARY[code],
                        }
                    )
                    self._write(data)
                return "saved"
            except _store_errors:
                return "failed"
