"""A folder of photos, the albums to sort them into, and the mark on each photo."""

import csv
import json
import os
import re
import shutil
from pathlib import Path

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"}
DEFAULT_ALBUMS = ["Family", "Friends"]
MAX_ALBUMS = 6


class LibraryError(ValueError):
    """A problem that can be shown to the user as it is."""


def natural_order(path):
    """Sorts IMG_9 before IMG_10."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.lower()) for part in re.split(r"(\d+)", path) if part]


def write_safely(path, text):
    """Replaces a file in one step, so a crash cannot leave it half written."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def file_inside(folder, relative):
    """The file at a relative path, or None if it is missing or outside the folder."""
    path = (folder / relative).resolve()
    return path if folder.resolve() in path.parents and path.is_file() else None


def clean_album_names(names):
    names = [str(name).strip() for name in names]
    if not 1 <= len(names) <= MAX_ALBUMS:
        raise LibraryError(f"Choose between 1 and {MAX_ALBUMS} albums.")
    for name in names:
        if not name or name.startswith(".") or len(name) > 60 or re.search(r'[/\\:*?"<>|\x00-\x1f]', name):
            raise LibraryError(
                "Albums are exported as folders, so a name cannot be empty, start with a dot, "
                'or contain any of / \\ : * ? " < > |'
            )
    if len({name.lower() for name in names}) < len(names):
        raise LibraryError("Each album needs a different name.")
    return names


class Library:
    """Photos are never changed. Albums and marks are saved in their own folder under `data`.

    A photo's mark is a list of album ids. An empty list means the photo was skipped, and a photo
    without a mark is still undecided.
    """

    def __init__(self, root, data, album_names=None):
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise LibraryError(f"This folder does not exist: {self.root}")
        if not self.photos():
            raise LibraryError(f"There are no photos in this folder: {self.root}")

        self.folder = find_saved_folder(self.root, Path(data))
        self.folder.mkdir(parents=True, exist_ok=True)
        self.export_folder = self.folder / "export"
        saved = read_saved(self.folder)
        if saved:
            self.albums, self.marks = saved["albums"], saved["marks"]
        else:
            names = clean_album_names(album_names or DEFAULT_ALBUMS)
            self.albums, self.marks = [{"id": str(i), "name": name} for i, name in enumerate(names, 1)], {}
        self.save()

    def photos(self):
        """Paths relative to the library folder, in natural order."""
        paths = []
        for folder, subfolders, files in os.walk(self.root):
            subfolders[:] = [name for name in subfolders if not name.startswith(".")]
            for name in files:
                if Path(name).suffix.lower() in PHOTO_TYPES and not name.startswith("."):
                    paths.append((Path(folder) / name).relative_to(self.root).as_posix())
        return sorted(paths, key=natural_order)

    def save(self):
        content = {"source": str(self.root), "albums": self.albums, "marks": self.marks}
        write_safely(self.folder / "marks.json", json.dumps(content, ensure_ascii=False, indent=1))

    def mark(self, changes):
        """Applies {photo: album ids, or None to clear the mark}. Nothing changes if any entry is wrong."""
        known = [album["id"] for album in self.albums]
        marks = dict(self.marks)
        for photo, albums in changes.items():
            if not file_inside(self.root, photo):
                raise LibraryError(f"This photo no longer exists: {photo}")
            if albums is None:
                marks.pop(photo, None)
            elif isinstance(albums, list) and all(album in known for album in albums):
                marks[photo] = [album for album in known if album in albums]
            else:
                raise LibraryError("The albums have changed. Reload the page.")
        self.marks = marks
        self.save()

    def set_albums(self, albums):
        """Renames, adds and removes albums. An entry without a known id is a new album."""
        names = clean_album_names([album.get("name", "") for album in albums])
        known = {album["id"] for album in self.albums}
        kept = [album.get("id") for album in albums if album.get("id") in known]
        if len(set(kept)) < len(kept):
            raise LibraryError("The same album was sent twice.")

        next_number = max([int(album_id) for album_id in known if album_id.isdigit()], default=0) + 1
        updated = []
        for album, name in zip(albums, names):
            album_id = album.get("id")
            if album_id not in known:
                album_id, next_number = str(next_number), next_number + 1
            updated.append({"id": album_id, "name": name})

        marks = {}
        for photo, ids in self.marks.items():
            remaining = [album["id"] for album in updated if album["id"] in ids]
            if remaining or not ids:  # a photo that was only in a removed album is undecided again
                marks[photo] = remaining
        self.albums, self.marks = updated, marks
        self.save()

    def export(self):
        """Copies each album into its own folder. Returns the number of photos in each album, by id."""
        remove_last_export(self.export_folder)
        self.export_folder.mkdir(exist_ok=True)
        counts = {album["id"]: 0 for album in self.albums}
        listing = self.export_folder / "albums.csv"
        with listing.open("w", newline="", encoding="utf-8") as file:
            rows = csv.writer(file)
            rows.writerow(["album", "photo", "copy"])
            for photo in self.photos():
                for album in self.albums:
                    if album["id"] not in self.marks.get(photo, []):
                        continue
                    copy = Path(album["name"]) / photo
                    # Listed before copying, so the next export can remove it even if this one is interrupted.
                    rows.writerow([album["name"], photo, copy.as_posix()])
                    file.flush()
                    (self.export_folder / copy).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self.root / photo, self.export_folder / copy)
                    counts[album["id"]] += 1
        return counts


def remove_last_export(folder):
    """Deletes only the copies listed by the last export, then any folders left empty."""
    listing = folder / "albums.csv"
    if not listing.exists():
        return
    with listing.open(newline="", encoding="utf-8") as file:
        copies = [file_inside(folder, row["copy"]) for row in csv.DictReader(file) if row.get("copy")]
    for copy in filter(None, copies):
        copy.unlink()
    for path, _, _ in os.walk(folder, topdown=False):
        if Path(path) != folder and not os.listdir(path):
            os.rmdir(path)
    listing.unlink()


def read_saved(folder):
    """Saved albums and marks, or None for a folder that is new to Keepers."""
    path = folder / "marks.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def find_saved_folder(root, data):
    """Where the marks for this photo folder are kept.

    Saved folders are named after the photo folder. A moved photo folder is recognised by its photos,
    and a different folder with the same name gets its own numbered folder.
    """
    name = root.name or "Photos"
    same_name = re.compile(re.escape(name) + r"( \d+)?")
    saved = {}
    if data.is_dir():
        for folder in sorted(data.iterdir()):
            content = read_saved(folder) if folder.is_dir() and same_name.fullmatch(folder.name) else None
            if content:
                saved[folder] = content
    for folder, content in saved.items():
        if content["source"] == str(root):
            return folder
    for folder, content in saved.items():
        marks = content["marks"]
        found = sum((root / photo).is_file() for photo in marks)
        if found * 2 > len(marks) and not Path(content["source"]).is_dir():
            return folder

    folder, number = data / name, 2
    while folder in saved:
        folder, number = data / f"{name} {number}", number + 1
    return folder
