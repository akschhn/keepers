"""Small previews for the grid, made in the background with the macOS `sips` tool."""

import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

GRID_SIZE = 480
LARGE_SIZE = 2400
BATCH = 60


def convert(photos, size, folder):
    """Writes a JPEG of each photo, named after the photo. Returns False if the conversion could not run."""
    command = ["sips", "-Z", str(size), "-s", "format", "jpeg", "-s", "formatOptions", "75"]
    try:
        subprocess.run([*command, *map(str, photos), "--out", str(folder)], capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


class Previews:
    def __init__(self, library):
        self.library = library
        self.folder = library.folder / "thumbs"
        self.available = shutil.which("sips") is not None
        self.first = ""  # the folder on screen, which is done first
        self.total = self.done = 0
        self.stopped = False

    def start(self):
        if self.available:
            self.folder.mkdir(exist_ok=True)
            threading.Thread(target=self.make_all, daemon=True).start()

    def stop(self):
        self.stopped = True

    def path(self, photo):
        """A .jpg keeps its name, and other types get .jpg added: a.heic -> a.heic.jpg"""
        return self.folder / (photo if photo.lower().endswith(".jpg") else f"{photo}.jpg")

    def make_all(self):
        photos = self.library.photos()
        waiting = [photo for photo in photos if not self.path(photo).exists()]
        self.total, self.done = len(photos), len(photos) - len(waiting)
        while waiting and not self.stopped:
            lead = next((photo for photo in waiting if photo.startswith(self.first)), waiting[0])
            # sips names its output after the photo without its type, so a batch has one folder and one type.
            kind = (Path(lead).parent, Path(lead).suffix)
            batch = [photo for photo in waiting if (Path(photo).parent, Path(photo).suffix) == kind][:BATCH]
            if not self.make(batch):
                self.available = False
                return
            finished = set(batch)
            waiting = [photo for photo in waiting if photo not in finished]
            self.done += len(batch)

    def make(self, batch):
        with tempfile.TemporaryDirectory(dir=self.folder, prefix=".") as temporary:
            if not convert([self.library.root / photo for photo in batch], GRID_SIZE, temporary):
                return False
            for photo in batch:
                made = Path(temporary) / f"{Path(photo).stem}.jpg"
                if made.exists():
                    self.path(photo).parent.mkdir(parents=True, exist_ok=True)
                    os.replace(made, self.path(photo))
        return True

    def large(self, photo):
        """A large JPEG of a HEIC photo, which most browsers cannot show. None if it cannot be made."""
        path = self.library.folder / "large" / f"{photo}.jpg"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent, prefix=".") as temporary:
                convert([self.library.root / photo], LARGE_SIZE, temporary)
                made = Path(temporary) / f"{Path(photo).stem}.jpg"
                if not made.exists():
                    return None
                os.replace(made, path)
        return path
