"""Projects: one product with its source folder, AXF files, drivers, testers and settings.

Uploaded files are copied, so a project never changes when the original is rebuilt.
The source folders stay where they are and are only read.
"""

import hashlib
import logging
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from . import axf, codemap, sources
from .codebase import Codebase
from .coverage import Merged
from .hub import Hub
from .store import Store

log = logging.getLogger(__name__)

# The two source folders of a project: prefix of what is stored about them, column with the folder, name for the user.
SOURCES = {"": ("source_root", "source"), "tester_": ("tester_root", "UfsTester source")}
ELF_MAGIC = b"\x7fELF"


class ProjectError(Exception):
    """The message is shown to the user."""


class Upload:
    """A file that is being received."""

    def __init__(self, folder: Path, kind: str, name: str):
        self.kind = kind
        self.name = re.split(r"[\\/]", name)[-1].strip()
        if not self.name.strip(".") or re.search(r'[<>:"|?*\x00-\x1f]', self.name):
            raise ProjectError("This file name cannot be used")
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"upload-{time.time_ns()}.part"
        self.size, self._hash, self._out = 0, hashlib.sha256(), self.path.open("wb")

    def write(self, data: bytes) -> None:
        if not self.size and data and self.kind in ("axf", "driver") and not data.startswith(ELF_MAGIC):
            raise ProjectError(
                f"{self.name} is not {'an AXF' if self.kind == 'axf' else 'a kernel module'} file"
            )
        self._out.write(data)
        self._hash.update(data)
        self.size += len(data)

    def close(self) -> str:
        self._out.close()
        return self._hash.hexdigest()


class Projects:
    def __init__(self, store: Store, hub: Hub, folder: Path):
        self._store, self._hub, self._folder = store, hub, folder
        self._pool = ThreadPoolExecutor(
            1, "prepare"
        )  # Large AXF files use a lot of memory, so one at a time.
        self._lock = threading.RLock()
        self._waiting: dict[int, int] = {}  # Unfinished preparations per project.
        self._progress: dict[int, str] = {}
        for project in store.projects():
            files = map(store.file, project["axfs"].values())
            old = any(
                index and not sources.current(folder / "index" / index)
                for index in (project["prepared"].get(f"{prefix}index") for prefix in SOURCES)
            )
            unread = any(
                f and (store.axf(f["sha256"]) is None or not self._map_path(f).is_file()) for f in files
            )
            if not project["prepared"] or old or unread:
                self._queue(project["id"])

    # Files

    def path(self, file: dict) -> Path:
        return self._folder / "files" / f"{file['kind']}-{file['sha256'][:16]}" / file["name"]

    def upload(self, kind: str, name: str) -> Upload:
        return Upload(self._folder / "files", kind, name)

    def finish(self, upload: Upload, project_id: int, image: str | None) -> dict:
        """Adds the file to the project. image: for an AXF, the image that it is."""
        sha = upload.close()
        if not upload.size:
            raise ProjectError(f"{upload.name} is empty")
        with self._lock:
            project = self._store.project(project_id)
            if not project:
                raise ProjectError("This project was removed")
            if project["axfs"].get(image):
                raise ProjectError(f"Remove the current {image} AXF first")
            file = self._store.file_by_hash(upload.kind, sha)
            if file:
                upload.path.unlink()
            else:
                target = self.path({"kind": upload.kind, "sha256": sha, "name": upload.name})
                target.parent.mkdir(exist_ok=True)
                upload.path.replace(target)
                file = self._store.add_file(upload.kind, upload.name, upload.size, sha)
            if upload.kind == "axf":
                self._store.change_project(project_id, axfs=project["axfs"] | {image: file["id"]})
                self._queue(project_id)
            elif file["id"] not in project["files"]:
                self._store.change_project(project_id, files=[*project["files"], file["id"]])
        self.changed()
        return file

    def cancel(self, upload: Upload) -> None:
        upload.close()
        upload.path.unlink(missing_ok=True)

    def rename_file(self, file_id: int, label: str) -> None:
        self._store.rename_file(file_id, label.strip() or self._store.file(file_id)["name"])
        self.changed()

    def remove_file(self, project_id: int, file_id: int) -> None:
        with self._lock:
            project = self._store.project(project_id)
            if not project:
                return
            self._store.change_project(
                project_id,
                files=[f for f in project["files"] if f != file_id],
                axfs={image: f for image, f in project["axfs"].items() if f != file_id},
            )
            self._drop_file(file_id)
            if file_id in project["axfs"].values():
                self._queue(project_id)  # What was wrong with this AXF no longer matters.
        self.changed()

    def _drop_file(self, file_id: int) -> None:
        """Deletes the copy when no project uses it any more."""
        file = self._store.file(file_id)
        if file and not any(file_id in (*p["files"], *p["axfs"].values()) for p in self._store.projects()):
            self._store.remove_file(file_id)
            self._drop_index(self._map_path(file).name)
            shutil.rmtree(self.path(file).parent, ignore_errors=True)

    # Projects

    @staticmethod
    def _check(name: str, source_root: str, tester_root: str = "") -> str:
        if not name.strip():
            raise ProjectError("Give the project a name")
        if not source_root or not Path(source_root).is_dir():
            raise ProjectError("The source folder does not exist")
        if tester_root and not Path(tester_root).is_dir():
            raise ProjectError("The UfsTester source folder does not exist")
        return name.strip()

    def add(self, name: str, source_root: str, settings: dict) -> int:
        project_id = self._store.add_project(self._check(name, source_root), source_root, settings)
        self._queue(project_id)
        return project_id

    def change(self, project_id: int, name: str, source_root: str, tester_root: str) -> None:
        old = self._store.project(project_id)
        name = self._check(name, source_root, tester_root)
        self._store.change_project(project_id, name=name, source_root=source_root, tester_root=tester_root)
        if (old["source_root"], old["tester_root"]) != (source_root, tester_root):
            self._queue(project_id)
        self.changed()

    def remove(self, project_id: int) -> None:
        with self._lock:
            old = self._store.project(project_id)
            self._store.remove_project(project_id)
            for file_id in (*old["files"], *old["axfs"].values()):
                self._drop_file(file_id)
        for prefix in SOURCES:
            self._drop_index(old["prepared"].get(f"{prefix}index"))
        self.changed()

    def _index_path(self, project: dict, prefix: str) -> Path | None:
        index = project["prepared"].get(f"{prefix}index")
        path = self._folder / "index" / index if index else None
        return path if path and sources.current(path) else None

    def _map_path(self, file: dict) -> Path:
        """Where the map of an AXF file is kept."""
        return self._folder / "index" / f"axf-{file['sha256'][:16]}-{codemap.FORMAT}.db"

    def code(self, project: dict, image: str, merged: Merged | None) -> Codebase:
        """What is known about the code of one image."""
        files = {i: self._store.file(f) for i, f in project["axfs"].items()}
        maps = {i: self._map_path(f) for i, f in files.items() if f and self._map_path(f).is_file()}
        return Codebase(
            {"firmware": project["source_root"], "tester": project["tester_root"]},
            {
                code: self._index_path(project, prefix)
                for code, prefix in (("firmware", ""), ("tester", "tester_"))
            },
            maps,
            image,
            merged,
            [r for r in self._store.rules(project["id"]) if r["state"] == "confirmed"],
        )

    def view(self) -> list[dict]:
        files = {f["id"]: f for f in self._store.files()}
        found = []
        for item in self._store.projects():
            prepared, axfs = item["prepared"], {}
            for image in item["axfs"]:
                if file := files.get(item["axfs"].get(image)):
                    stats = self._store.axf(file["sha256"])
                    axfs[image] = file | {
                        "stats": stats and {k: v for k, v in stats.items() if k != "sources"}
                    }
            found.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "source_root": item["source_root"],
                    "tester_root": item["tester_root"],
                    "tester_sources": prepared.get("tester_sources"),
                    "axfs": axfs,
                    "files": [files[f] for f in reversed(item["files"]) if f in files],
                    "state": "preparing"
                    if item["id"] in self._waiting
                    else "failed"
                    if prepared.get("problem")
                    else "ready",
                    "progress": self._progress.get(item["id"], ""),
                    "problem": prepared.get("problem", ""),
                    "sources": prepared.get("sources"),
                    "matches": prepared.get("matches", {}),
                    "maps": prepared.get("maps", {}),
                    "prepared_at": prepared.get("at"),
                }
            )
        return found

    # Preparing: index the source, read the AXF files, then compare the two.

    def changed(self) -> None:
        self._hub.send({"type": "projects"})

    def _say(self, project_id: int, text: str) -> None:
        self._progress[project_id] = text
        self.changed()

    def _queue(self, project_id: int, again: bool = False) -> None:
        with self._lock:
            self._waiting[project_id] = self._waiting.get(project_id, 0) + 1
            if self._waiting[project_id] == 1:
                self._progress[project_id] = "Waiting"
        self.changed()
        self._pool.submit(self._prepare, project_id, again)

    def prepare_again(self, project_id: int) -> None:
        """After the source code has changed."""
        self._queue(project_id, again=True)

    def _drop_index(self, index: str | None) -> None:
        if index:
            try:
                (self._folder / "index" / index).unlink(missing_ok=True)
            except OSError:  # Windows: a search still has it open.
                log.warning("Old source index %s could not be removed", index)

    def _prepare(self, project_id: int, again: bool) -> None:
        problems = []
        # The AXF files are read even when the source is unusable, because coverage only needs them.
        for work in (
            *(partial(self._index, project_id, again, prefix) for prefix in SOURCES),
            partial(self._match, project_id),
        ):
            try:
                work()
            except (axf.AxfError, OSError) as e:
                problems.append(str(e))
            except Exception as e:
                log.exception("Preparing project %s failed", project_id)
                problems.append(f"Unexpected error: {e}")
        with self._lock:
            self._save(project_id, problem=". ".join(problems), at=time.time())
            self._waiting[project_id] -= 1
            if not self._waiting[project_id]:
                del self._waiting[project_id]
                self._progress.pop(project_id, None)
        self.changed()

    def _save(self, project_id: int, **values) -> None:
        project = self._store.project(project_id)
        if project:
            self._store.change_project(project_id, prepared=project["prepared"] | values)

    def _index(self, project_id: int, again: bool, prefix: str) -> None:
        """A new AXF does not change the source, so the index is kept then."""
        project = self._store.project(project_id)
        if not project:
            return
        column, what = SOURCES[prefix]
        root, old = project[column], project["prepared"]
        old_index, old_root = old.get(f"{prefix}index"), old.get(f"{prefix}root", root)
        usable = old_index and sources.current(self._folder / "index" / old_index)
        if not again and usable and old_root == root:
            return

        def save(index: str | None, found: dict | None) -> None:
            self._save(
                project_id, **{f"{prefix}index": index, f"{prefix}sources": found, f"{prefix}root": root}
            )

        if not root:  # The tester source is optional.
            save(None, None)
            self._drop_index(old_index)
            return
        last = 0.0

        def progress(done: int, total: int) -> None:
            nonlocal last
            if time.monotonic() - last > 0.5:
                last = time.monotonic()
                self._say(project_id, f"Indexing {what}: {done:,} of {total:,} files")

        self._say(project_id, f"Indexing {what}")
        index = f"{prefix}{project_id}-{time.time_ns()}.db"
        try:
            found = sources.build(Path(root), self._folder / "index" / index, progress)
            if not found["files"]:
                raise OSError(f"The {what} folder contains no C or C++ files")
        except BaseException:
            self._drop_index(index)
            if old_root != root:  # The old index is of another folder.
                save(None, None)
                if not prefix:
                    self._save(project_id, matches={})
                self._drop_index(old_index)
            raise
        with self._lock:
            now = self._store.project(project_id)
            if not now or now[column] != root:
                self._drop_index(index)  # Changed meanwhile. A newer job is waiting.
                return
            found["skipped"] = found["skipped"][:20]
            save(index, found)
        self._drop_index(old_index)

    def _match(self, project_id: int) -> None:
        project = self._store.project(project_id)
        if not project or not project["axfs"]:
            return
        self._say(project_id, "Comparing source with the AXF files")
        names, matches, problems = axf.index_sources(Path(project["source_root"])), {}, []
        maps = {}
        for image, file_id in project["axfs"].items():
            file = self._store.file(file_id)
            if not file:  # Removed meanwhile.
                continue
            stats = self._store.axf(file["sha256"])
            if stats is None:
                self._say(project_id, f"Reading symbols and lines of the {image} AXF")
                try:
                    stats = axf.analyse(self.path(file))
                except (axf.AxfError, OSError) as e:
                    problems.append(f"{image} AXF: {e}")
                    continue
                self._store.save_axf(file["sha256"], stats)
            match = axf.match_sources(stats["sources"], names)
            matches[image] = {
                "total": match["total"],
                "found": match["found"],
                "missing": match["missing"][:20],
                "ambiguous": match["ambiguous"][:20],
            }
            maps[image] = self._read_map(project_id, image, file)
        self._save(project_id, matches=matches, maps=maps)
        if problems:
            raise axf.AxfError(". ".join(problems))

    def _read_map(self, project_id: int, image: str, file: dict) -> dict:
        """Figures of the code map. Without a map the project still works, but agents know less."""
        target = self._map_path(file)
        try:
            if target.is_file():
                return codemap.info(target)
            self._say(project_id, f"Reading calls and macros of the {image} AXF")
            return codemap.build(self.path(file), target)
        except (axf.AxfError, OSError) as e:
            return {"problem": str(e)}
        except Exception as e:
            log.exception("The code map of %s could not be built", file["name"])
            return {"problem": f"Unexpected error: {e}"}
