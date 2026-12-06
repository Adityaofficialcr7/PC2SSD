# Folder Sync

Folder Sync is a small Windows desktop application for matching and synchronizing folders from a PC to an SSD. The app starts with a source folder on the PC, searches a selected SSD drive for directories that have the same final folder name, and helps you identify files that exist on the PC but are missing from the SSD copy.

The intended use case is moving or consolidating data while preserving existing destination files. Folder Sync does not perform a destructive mirror operation: it never overwrites an existing SSD file and does not delete files from either location.

## How it works

1. **Select a PC source folder** — Enter or browse to the folder that contains the files you want to copy.
2. **Choose an SSD drive** — Select the destination drive from the list detected by the application.
3. **Search for matching folders** — Folder Sync recursively searches the selected drive for folders with the same name as the last component of the PC path.
4. **Review and select a destination** — Choose the matching SSD folder that corresponds to the source folder. If multiple matches are found, each matching path is shown for review.
5. **Check for missing files** — The app compares the two folders and lists regular files found on the PC that are absent from the SSD location.
6. **Copy selected files** — Use Ctrl-click or Shift-click to select one or more missing files, confirm the operation, and copy them to the corresponding relative locations on the SSD.
7. **Verify the result** — Folder Sync checks the destination again after copying so any remaining missing files can be selected in a later pass.

## Safety and behavior

- Existing destination files are never overwritten, even if they differ from the source file.
- Source files are never deleted or modified by the copy operation.
- Only regular files are copied.
- Symbolic links and junctions are skipped during folder search and file scanning.
- Empty folders are not created or copied.
- The app reports folders that it could not inspect. If access to any directory is denied or otherwise fails, search results may be incomplete.
- Relative directory structure is preserved beneath the selected destination folder.
- Copy operations require confirmation before they begin.

## Requirements

- Windows
- Python 3.10 or later
- Tkinter/Tcl support
- `folder_sync.py` and `test_folder_sync.py`

## Running the application

1. Install Python 3.10 or later with Tcl/Tk support.
2. Download or clone this repository.
3. Keep `folder_sync.py` and `test_folder_sync.py` in the same folder.
4. Double-click `folder_sync.py`, or open PowerShell in the project directory and run:

```powershell
python folder_sync.py
```

In the app:

1. Enter or browse to the PC source folder.
2. Select the SSD drive.
3. Choose **Search SSD for matching folders**.
4. Select the intended destination from the matching folder paths.
5. Choose **Check for missing files**.
6. Select the missing files you want to copy.
7. Choose **Copy selected missing files from PC to SSD**, then confirm with **Start selected copy**.

## Running tests

Run the included unit tests from the project directory:

```powershell
python -m unittest -v
```

The tests cover core folder matching, file scanning, and missing-file detection behavior.

## Limitations

- Folder matching is based on the final folder name in the selected PC path.
- A matching destination is not identified automatically beyond presenting a list of matches.
- Recursive searches are limited by Windows access permissions and the number and size of folders on the selected drive.
- Files are identified as missing based on their relative paths rather than by file content or checksums.
- The tool is designed for file copying workflows, not full disk-image migration or operating-system transfers.

## Contributing

Bug reports, feature suggestions, tests, and pull requests are welcome. Please describe the Windows version and Python environment when reporting an issue.
