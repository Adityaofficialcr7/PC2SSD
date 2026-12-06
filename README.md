# Folder Sync

A small Windows desktop app for finding every folder on a selected drive
whose name matches the final folder name in a PC path. Select a result to
compare its files with the PC folder. Existing SSD files are never
overwritten.

## Run

1. Install Python 3.10 or later with Tcl/Tk support.
2. Keep `folder_sync.py` and `test_folder_sync.py` in the same folder.
3. Double-click `folder_sync.py`, or run `python folder_sync.py` in PowerShell.
4. Enter or browse to the PC folder path. Select the SSD drive from the list
   and choose **Search SSD for matching folders**. The app searches that whole
   drive recursively for folders with the same name as the final folder in the
   PC path.
5. Select the intended destination from the matching paths, then choose
   **Check for missing files**.
6. Use Ctrl-click or Shift-click to select only the missing files to copy.
   Select **Copy selected missing files from PC to SSD**, then **Start selected
   copy** and confirm. After copying, the app checks again so remaining
   missing files can be selected in another pass.

Only regular files are copied; symbolic links and junctions are skipped during
search and file scanning. Existing files are preserved even if their contents
differ. Empty folders are not copied. The search reports folders it could not
inspect; if any are inaccessible, the results may be incomplete.

## Run tests

```powershell
python -m unittest -v
```
