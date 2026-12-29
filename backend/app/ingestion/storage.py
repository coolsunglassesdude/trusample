"""Write-once storage for original files, and for what is made from them."""

import hashlib
import os
import stat
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class StoredObject:
    size_bytes: int
    sha256: str


class Draft:
    """A file that nothing can find until ``publish`` gives it its key."""

    def __init__(self, stream: BinaryIO, path: Path, target: Path):
        # A real file, because another process may write it.
        self.stream = stream
        self.is_published = False
        self._path = path
        self._target = target

    def publish(self) -> int:
        """Close it and make it read-only, all at once. Return its size."""
        self.stream.flush()
        os.fsync(self.stream.fileno())
        size = os.fstat(self.stream.fileno()).st_size
        self.stream.close()  # Windows can't rename an open file
        self._path.chmod(stat.S_IREAD)
        self._path.rename(self._target)
        self.is_published = True
        return size


class OriginalStorage(Protocol):
    """Implement this to move originals to cloud object storage later."""

    def save(self, key: str, stream: BinaryIO) -> StoredObject:
        """Store the exact bytes. Must fail if ``key`` already exists."""

    def open(self, key: str) -> BinaryIO:
        """Open an original for reading only.

        It must be a real file, because it is handed over to another process.
        """

    def draft(self, key: str) -> AbstractContextManager[Draft]:
        """A new empty file. At the end it is deleted, unless it was published."""

    def discard(self, key: str) -> None:
        """Undo a save whose database record could not be created."""

    def discard_others(self, key: str) -> None:
        """Delete every other file in the folder of ``key``, also unfinished drafts.

        May be repeated. Raises OSError if some are left.
        """

    def discard_folder(self, folder: str) -> None:
        """Delete every original whose key starts with ``folder/``. May be repeated.

        Raises OSError if some are left, after trying all of them.
        """


class LocalOriginalStorage:
    def __init__(self, root: Path):
        self._root = Path(os.path.abspath(root))

    def save(self, key: str, stream: BinaryIO) -> StoredObject:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        stream.seek(0)
        # Mode "x" refuses to overwrite an existing file.
        with path.open("xb") as target:
            try:
                while chunk := stream.read(_CHUNK):
                    target.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                target.flush()
                os.fsync(target.fileno())
            except BaseException:
                target.close()
                path.unlink(missing_ok=True)
                raise
        path.chmod(stat.S_IREAD)
        return StoredObject(size, digest.hexdigest())

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    @contextmanager
    def draft(self, key: str) -> Iterator[Draft]:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        path = target.with_name(f"{target.name}.part")
        with path.open("x+b") as stream:
            draft = Draft(stream, path, target)
            try:
                yield draft
            finally:
                if not draft.is_published:
                    # Whoever used it learns of the error that led here, not of this one.
                    with suppress(OSError):
                        stream.close()
                    with suppress(OSError):
                        _delete(path)

    def discard(self, key: str) -> None:
        _delete(self._path(key))

    def discard_others(self, key: str) -> None:
        kept = self._path(key)
        for path in kept.parent.glob("*"):
            if path != kept:
                with suppress(FileNotFoundError):  # something else deleted it meanwhile
                    _delete(path)

    def discard_folder(self, folder: str) -> None:
        root = self._path(folder)
        if root == self._root:
            raise ValueError("The whole storage directory can't be discarded")
        failure: OSError | None = None
        # The contents of a folder come after it, so go backwards.
        for path in sorted([root, *root.rglob("*")], reverse=True):
            try:
                if path.is_dir():
                    path.rmdir()
                elif path.exists():
                    _delete(path)
            except FileNotFoundError:
                pass  # something else deleted it meanwhile
            except OSError as error:
                failure = failure or error
        if failure:
            raise failure

    def _path(self, key: str) -> Path:
        # Keys are generated by the server; this is a second line of defence.
        # Not Path.resolve(): on Windows its result can change form while another
        # upload is creating the same folder, which would fail this check.
        path = Path(os.path.abspath(self._root / key))
        if not path.is_relative_to(self._root):
            raise ValueError("Storage key escapes the storage directory")
        return path


def _delete(path: Path) -> None:
    path.chmod(stat.S_IREAD | stat.S_IWRITE)  # Windows won't delete read-only
    path.unlink()
