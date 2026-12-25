"""The folders and files that make up one storage location."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from dns_inspector.core.errors import StorageError


@dataclass(frozen=True, slots=True)
class StorageLayout:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "data" / "inspector.db"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logos(self) -> Path:
        """Images the user added to reference profiles."""
        return self.root / "assets" / "providers"

    @property
    def settings(self) -> Path:
        return self.root / "settings.json"

    @property
    def lock(self) -> Path:
        return self.root / "data" / "inspector.lock"

    def has_data(self) -> bool:
        """False also when the system refuses access; `ensure` then reports the reason."""
        try:
            return self.database.is_file()
        except OSError:
            return False

    def ensure(self) -> None:
        """Create the folders and prove that files can be written there."""
        try:
            for folder in (self.database.parent, self.exports, self.logs, self.backups):
                folder.mkdir(parents=True, exist_ok=True)
            probe = self.database.parent / f".write-test-{uuid.uuid4().hex}"
            probe.write_bytes(b"")
            probe.unlink()
        except OSError as exc:
            raise StorageError(
                f"This folder cannot be used for storage:\n{self.root}\n{exc.strerror or exc}"
            ) from exc
