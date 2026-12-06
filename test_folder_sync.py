import tempfile
import unittest
from pathlib import Path

from folder_sync import (
    copy_missing_files,
    find_matching_folders,
    scan_missing_files,
    validate_paths,
)


class FolderSyncTests(unittest.TestCase):
    def test_search_finds_all_matching_folder_paths_recursively(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            drive_root = Path(temporary_directory)
            first = drive_root / "Photos"
            second = drive_root / "Archive" / "Photos"
            first.mkdir()
            second.mkdir(parents=True)
            (drive_root / "Documents").mkdir()

            result = find_matching_folders(drive_root, "Photos")

            self.assertEqual(set(result.matches), {first, second})
            self.assertEqual(result.inaccessible_count, 0)

    def test_validation_uses_selected_destination_and_rejects_source_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "PC" / "Photos"
            destination = root / "SSD" / "Archive" / "Photos"
            source.mkdir(parents=True)
            destination.mkdir(parents=True)

            self.assertEqual(validate_paths(source, destination), (source, destination))
            with self.assertRaises(ValueError):
                validate_paths(source, source)

    def test_scans_nested_files_and_leaves_existing_files_out_of_copy_plan(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "PC" / "Photos"
            destination = root / "SSD" / "Photos"
            (source / "trip").mkdir(parents=True)
            (destination / "trip").mkdir(parents=True)
            (source / "trip" / "new.jpg").write_bytes(b"new")
            (source / "trip" / "existing.jpg").write_bytes(b"from PC")
            (destination / "trip" / "existing.jpg").write_bytes(b"keep SSD copy")

            plan = scan_missing_files(source, destination)

            self.assertEqual(plan.missing, (Path("trip") / "new.jpg",))
            self.assertEqual(plan.conflicts, ())

            copied, skipped, errors = copy_missing_files(source, destination, plan.missing)

            self.assertEqual((copied, skipped, errors), (1, 0, ()))
            self.assertEqual((destination / "trip" / "new.jpg").read_bytes(), b"new")
            self.assertEqual(
                (destination / "trip" / "existing.jpg").read_bytes(), b"keep SSD copy"
            )

    def test_copy_can_be_limited_to_selected_missing_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "PC" / "Documents"
            destination = root / "SSD" / "Documents"
            source.mkdir(parents=True)
            destination.mkdir(parents=True)
            for name in ("one.txt", "two.txt", "three.txt"):
                (source / name).write_text(name, encoding="utf-8")

            selected = (Path("one.txt"), Path("three.txt"))
            copied, skipped, errors = copy_missing_files(source, destination, selected)

            self.assertEqual((copied, skipped, errors), (2, 0, ()))
            self.assertTrue((destination / "one.txt").is_file())
            self.assertFalse((destination / "two.txt").exists())
            self.assertTrue((destination / "three.txt").is_file())

    def test_copy_does_not_overwrite_file_created_after_scan(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "PC" / "Documents"
            destination = root / "SSD" / "Documents"
            source.mkdir(parents=True)
            destination.mkdir(parents=True)
            (source / "notes.txt").write_bytes(b"source")
            plan = scan_missing_files(source, destination)
            (destination / "notes.txt").write_bytes(b"created after scan")

            copied, skipped, errors = copy_missing_files(source, destination, plan.missing)

            self.assertEqual((copied, skipped, errors), (0, 1, ()))
            self.assertEqual((destination / "notes.txt").read_bytes(), b"created after scan")

    def test_scan_reports_destination_file_directory_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "PC" / "Music"
            destination = root / "SSD" / "Music"
            source.mkdir(parents=True)
            destination.mkdir(parents=True)
            (source / "track.mp3").write_bytes(b"audio")
            (destination / "track.mp3").mkdir()

            plan = scan_missing_files(source, destination)

            self.assertEqual(plan.missing, ())
            self.assertEqual(len(plan.conflicts), 1)


if __name__ == "__main__":
    unittest.main()
