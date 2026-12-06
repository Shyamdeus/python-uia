import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast
from uuid import uuid4

from filelock import FileLock, Timeout
from playwright.async_api import StorageState

from .models import ErrorCode, Profile, UIAError


class ProfileStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._db = directory / "profiles.sqlite3"
        with self._connection() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS profiles "
                "(id TEXT PRIMARY KEY, alias TEXT NOT NULL UNIQUE)"
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._db)) as db, db:
            yield db

    def create(self, alias: str) -> Profile:
        alias = alias.strip()
        if not alias or len(alias) > 100:
            raise ValueError("Use a profile name between 1 and 100 characters.")
        profile = Profile(profile_id=uuid4().hex, alias=alias)
        try:
            with self._connection() as db:
                db.execute("INSERT INTO profiles VALUES (?, ?)", (profile.profile_id, alias))
        except sqlite3.IntegrityError as exc:
            raise UIAError(
                ErrorCode.PROFILE_EXISTS, "That profile name is already in use."
            ) from exc
        return profile

    def list(self) -> tuple[Profile, ...]:
        with self._connection() as db:
            return tuple(
                Profile(profile_id=profile_id, alias=alias)
                for profile_id, alias in db.execute("SELECT id, alias FROM profiles ORDER BY alias")
            )

    def lock(self, profile_id: str) -> FileLock:
        with self._connection() as db:
            exists = db.execute("SELECT 1 FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        if not exists:
            raise UIAError(ErrorCode.PROFILE_NOT_FOUND, "Profile not found.")
        lock = FileLock(self.directory / f"{profile_id}.lock", thread_local=False)
        try:
            lock.acquire(timeout=0)
        except Timeout as exc:
            raise UIAError(ErrorCode.PROFILE_IN_USE, "The profile is already open.") from exc

        try:
            with self._connection() as db:
                exists = db.execute("SELECT 1 FROM profiles WHERE id = ?", (profile_id,)).fetchone()
            if not exists:
                raise UIAError(ErrorCode.PROFILE_NOT_FOUND, "Profile not found.")
        except BaseException:
            lock.release()
            raise
        return lock

    def delete(self, profile_id: str) -> None:
        lock = self.lock(profile_id)
        try:
            self._state_path(profile_id).unlink(missing_ok=True)
            with self._connection() as db:
                db.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
        finally:
            lock.release()

    def _state_path(self, profile_id: str) -> Path:
        return self.directory / f"{profile_id}.state.enc"

    def read_state(self, profile_id: str) -> StorageState | None:
        path = self._state_path(profile_id)
        if not path.exists():
            return None
        try:
            return self._decrypt(profile_id, path.read_bytes())
        except (OSError, ValueError) as exc:
            raise UIAError(
                ErrorCode.STATE_UNAVAILABLE, "Saved session state could not be read."
            ) from exc

    @staticmethod
    def _decrypt(profile_id: str, content: bytes) -> StorageState:
        from .storage import decrypt

        decoded = json.loads(decrypt(profile_id, content))
        if not isinstance(decoded, dict):
            raise ValueError("Invalid saved browser state.")
        return cast(StorageState, decoded)

    def save_state(self, profile_id: str, state: StorageState) -> None:
        try:
            from .storage import cipher

            encrypted = cipher(profile_id, create=True).encrypt(json.dumps(state).encode("utf-8"))
            temporary: Path | None = None
            try:
                with NamedTemporaryFile(dir=self.directory, delete=False) as payload:
                    temporary = Path(payload.name)
                    payload.write(encrypted)
                    payload.flush()
                    os.fsync(payload.fileno())
                temporary.replace(self._state_path(profile_id))
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            raise UIAError(
                ErrorCode.STATE_UNAVAILABLE, "Saved session state could not be written."
            ) from exc
