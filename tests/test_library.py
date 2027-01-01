import tempfile
import unittest
from pathlib import Path

from keepers.library import Library, LibraryError


class LibraryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.data = self.base / "data"
        self.trip = self.make_photos("Trip", "a10.jpg", "a9.JPG", "Coast/b1.heic", "Coast/b2.png", "notes.txt")

    def make_photos(self, folder, *names):
        for name in names:
            path = self.base / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        return self.base / folder

    def open(self, root=None, albums=("Family", "Friends", "Print")):
        return Library(root or self.trip, self.data, albums)

    def exported(self, library):
        paths = library.export_folder.rglob("*")
        return sorted(path.relative_to(library.export_folder).as_posix() for path in paths if path.is_file())

    def test_photos_are_found_at_every_level_in_natural_order(self):
        self.assertEqual(self.open().photos(), ["a9.JPG", "a10.jpg", "Coast/b1.heic", "Coast/b2.png"])

    def test_a_folder_without_photos_is_refused(self):
        (self.base / "Empty").mkdir()
        for folder in ("Empty", "Missing"):
            with self.assertRaises(LibraryError):
                self.open(self.base / folder)

    def test_marks_are_kept_when_the_folder_is_opened_again(self):
        self.open().mark({"a9.JPG": ["3", "1"], "a10.jpg": [], "Coast/b1.heic": ["2"]})
        library = self.open(albums=["Ignored"])
        self.assertEqual(library.marks, {"a9.JPG": ["1", "3"], "a10.jpg": [], "Coast/b1.heic": ["2"]})
        library.mark({"a10.jpg": None})
        self.assertNotIn("a10.jpg", self.open().marks)

    def test_a_wrong_change_changes_nothing(self):
        library = self.open()
        (self.base / "secret.jpg").write_text("outside")
        for photo, albums in (("../secret.jpg", ["1"]), ("missing.jpg", ["1"]), ("a10.jpg", ["9"]), ("a10.jpg", "1")):
            with self.assertRaises(LibraryError):
                library.mark({"a9.JPG": ["1"], photo: albums})
        self.assertEqual(library.marks, {})

    def test_albums_can_be_renamed_added_and_removed(self):
        library = self.open()
        library.mark({"a9.JPG": ["1", "2"], "a10.jpg": ["2"], "Coast/b2.png": []})
        library.set_albums([{"id": "1", "name": "Home"}, {"id": "3", "name": "Print"}, {"name": "Grandparents"}])
        self.assertEqual([album["id"] for album in library.albums], ["1", "3", "4"])
        self.assertEqual(library.marks, {"a9.JPG": ["1"], "Coast/b2.png": []})

    def test_album_names_must_work_as_folder_names(self):
        library = self.open()
        for names in ([], [""], ["../up"], [".hidden"], ["Same", "same"], list("abcdefg")):
            with self.assertRaises(LibraryError):
                library.set_albums([{"name": name} for name in names])

    def test_export_copies_each_album_and_replaces_only_its_own_copies(self):
        library = self.open()
        library.mark({"a9.JPG": ["1", "2"], "Coast/b1.heic": ["1"], "a10.jpg": []})
        self.assertEqual(library.export(), {"1": 2, "2": 1, "3": 0})
        copies = ["Family/Coast/b1.heic", "Family/a9.JPG", "Friends/a9.JPG", "albums.csv"]
        self.assertEqual(self.exported(library), copies)

        (library.export_folder / "Family" / "mine.txt").write_text("added by hand")
        library.mark({"a9.JPG": ["2"], "Coast/b1.heic": None})
        library.export()
        self.assertEqual(self.exported(library), ["Family/mine.txt", "Friends/a9.JPG", "albums.csv"])
        self.assertTrue((self.trip / "a9.JPG").exists())

    def test_a_moved_folder_keeps_its_marks(self):
        self.open().mark({"a9.JPG": ["1"]})
        (self.base / "Archive").mkdir()
        moved = self.trip.rename(self.base / "Archive" / "Trip")
        self.assertEqual(self.open(moved).marks, {"a9.JPG": ["1"]})

    def test_another_folder_with_the_same_name_starts_empty(self):
        self.open().mark({"a9.JPG": ["1"]})
        other = self.open(self.make_photos("Other/Trip", "a9.JPG"))
        self.assertEqual(other.marks, {})
        self.assertEqual(other.folder.name, "Trip 2")
        self.assertEqual(self.open().marks, {"a9.JPG": ["1"]})


if __name__ == "__main__":
    unittest.main()
