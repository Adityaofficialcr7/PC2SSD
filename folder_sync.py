from __future__ import annotations

import os
import queue
import shutil
import stat
import string
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable


@dataclass(frozen=True)
class SyncPlan:
    missing: tuple[Path, ...]
    conflicts: tuple[str, ...]
    skipped_symlinks: int


@dataclass(frozen=True)
class FolderSearchResult:
    matches: tuple[Path, ...]
    inaccessible_count: int
    errors: tuple[str, ...]
    visited_directories: int


def available_drive_roots() -> tuple[str, ...]:
    return tuple(
        f"{letter}:\\"
        for letter in string.ascii_uppercase
        if os.path.isdir(f"{letter}:\\")
    )


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if is_junction and is_junction(path):
        return True
    if os.name == "nt":
        try:
            attributes = path.stat(follow_symlinks=False).st_file_attributes
        except OSError:
            return False
        return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return False


def validate_paths(source: Path, destination: Path) -> tuple[Path, Path]:
    source = source.expanduser().resolve(strict=True)
    destination = destination.expanduser()
    if _is_link_or_junction(destination):
        raise ValueError("The selected SSD folder is a symbolic link or junction.")
    destination = destination.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Choose an existing source folder.")
    if not destination.is_dir():
        raise ValueError("Choose an existing matching folder on the SSD.")
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError("The source and destination folders must not contain one another.")
    return source, destination


def find_matching_folders(
    drive_root: Path,
    folder_name: str,
    progress: Callable[[int, Path], None] | None = None,
) -> FolderSearchResult:
    drive_root = drive_root.expanduser().resolve(strict=True)
    if not drive_root.is_dir():
        raise ValueError("Choose an available SSD drive.")
    if not folder_name:
        raise ValueError("The PC folder path must end with a folder name.")

    matches: list[Path] = []
    errors: list[str] = []
    inaccessible_count = 0
    visited_directories = 0

    def record_error(error: OSError) -> None:
        nonlocal inaccessible_count
        inaccessible_count += 1
        if len(errors) < 25:
            errors.append(str(error))

    for folder, directories, _filenames in os.walk(
        drive_root, topdown=True, followlinks=False, onerror=record_error
    ):
        folder_path = Path(folder)
        visited_directories += 1
        if folder_path.name.casefold() == folder_name.casefold():
            matches.append(folder_path)

        directories[:] = [
            name
            for name in directories
            if not _is_link_or_junction(folder_path / name)
        ]
        if progress is not None and visited_directories % 250 == 0:
            progress(visited_directories, folder_path)

    if progress is not None:
        progress(visited_directories, drive_root)
    matches.sort(key=lambda path: str(path).casefold())
    return FolderSearchResult(
        tuple(matches), inaccessible_count, tuple(errors), visited_directories
    )


def _destination_status(destination: Path, relative_path: Path) -> tuple[str, str]:
    current = destination
    if _is_link_or_junction(current):
        return "conflict", f"Destination is a symbolic link or junction: {current}"

    for index, part in enumerate(relative_path.parts):
        current = current / part
        is_final = index == len(relative_path.parts) - 1
        if _is_link_or_junction(current):
            return "conflict", f"Destination path contains a symbolic link or junction: {current}"
        if os.path.lexists(current):
            if is_final and current.is_file():
                return "present", ""
            if not current.is_dir():
                return "conflict", f"Destination path is not a folder: {current}"
            if is_final:
                return "conflict", f"A folder already exists where a file should be: {current}"
    return "missing", ""


def scan_missing_files(source: Path, destination: Path) -> SyncPlan:
    missing: list[Path] = []
    conflicts: list[str] = []
    skipped_symlinks = 0

    def raise_walk_error(error: OSError) -> None:
        raise error

    for folder, directories, filenames in os.walk(source, followlinks=False, onerror=raise_walk_error):
        folder_path = Path(folder)
        linked_directories = [name for name in directories if _is_link_or_junction(folder_path / name)]
        skipped_symlinks += len(linked_directories)
        directories[:] = [name for name in directories if name not in linked_directories]

        for filename in filenames:
            source_file = folder_path / filename
            if _is_link_or_junction(source_file):
                skipped_symlinks += 1
                continue
            relative_path = source_file.relative_to(source)
            status, reason = _destination_status(destination, relative_path)
            if status == "missing":
                missing.append(relative_path)
            elif status == "conflict":
                conflicts.append(f"{relative_path}: {reason}")

    return SyncPlan(tuple(missing), tuple(conflicts), skipped_symlinks)


def _copy_exclusive(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with source.open("rb") as source_file:
            with destination.open("xb") as destination_file:
                created = True
                shutil.copyfileobj(source_file, destination_file)
        shutil.copystat(source, destination, follow_symlinks=False)
    except Exception as error:
        if created:
            try:
                destination.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                raise OSError(
                    f"{error}; additionally, the partial file could not be removed: {cleanup_error}"
                ) from error
        raise


def copy_missing_files(
    source: Path,
    destination: Path,
    relative_files: tuple[Path, ...],
    progress: Callable[[int, int, Path], None] | None = None,
) -> tuple[int, int, tuple[str, ...]]:
    copied = 0
    skipped = 0
    errors: list[str] = []

    for index, relative_path in enumerate(relative_files, start=1):
        destination_file = destination / relative_path
        status, reason = _destination_status(destination, relative_path)
        if status == "present":
            skipped += 1
        elif status == "conflict":
            errors.append(f"{relative_path}: {reason}")
        else:
            try:
                _copy_exclusive(source / relative_path, destination_file)
                copied += 1
            except OSError as error:
                errors.append(f"{relative_path}: {error}")
        if progress is not None and (index % 25 == 0 or index == len(relative_files)):
            progress(index, len(relative_files), relative_path)

    return copied, skipped, tuple(errors)


class FolderSyncApp:
    MAX_DISPLAY_ROWS = 1000

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Folder Sync - Copy Missing Files")
        self.root.minsize(900, 720)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.source_var = tk.StringVar()
        self.drive_var = tk.StringVar()
        self.target_var = tk.StringVar(value="No matching SSD folder selected.")
        self.summary_var = tk.StringVar(value="Enter the PC folder and select the SSD drive.")
        self.copy_selected_var = tk.BooleanVar(value=False)
        self.search_results: tuple[Path, ...] = ()
        self.displayed_results: dict[str, Path] = {}
        self.selected_folder: Path | None = None
        self.missing_files: tuple[Path, ...] = ()
        self.displayed_files: dict[str, Path] = {}
        self.busy = False

        self._build_ui()
        self.source_var.trace_add("write", self._on_inputs_changed)
        self.drive_combo.bind("<<ComboboxSelected>>", self._on_inputs_changed)
        self.root.after(100, self._process_events)

    def _build_ui(self) -> None:
        frame = ttk.Frame(self.root, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(3, weight=1)
        frame.rowconfigure(7, weight=2)

        ttk.Label(frame, text="Folder on this PC").grid(row=0, column=0, sticky="w", pady=5)
        self.source_entry = ttk.Entry(frame, textvariable=self.source_var)
        self.source_entry.grid(row=0, column=1, sticky="ew", padx=8, pady=5)
        self.source_button = ttk.Button(frame, text="Browse...", command=self._browse_source)
        self.source_button.grid(row=0, column=2, pady=5)

        ttk.Label(frame, text="SSD drive").grid(row=1, column=0, sticky="w", pady=5)
        drive_roots = available_drive_roots()
        self.drive_combo = ttk.Combobox(
            frame, textvariable=self.drive_var, values=drive_roots, state="readonly"
        )
        self.drive_combo.grid(row=1, column=1, sticky="ew", padx=8, pady=5)
        self.refresh_button = ttk.Button(frame, text="Refresh drives", command=self._refresh_drives)
        self.refresh_button.grid(row=1, column=2, pady=5)
        if drive_roots:
            self.drive_var.set(drive_roots[0])

        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 10))
        self.search_button = ttk.Button(
            buttons, text="Search SSD for matching folders", command=self._start_search
        )
        self.search_button.pack(side="left")
        self.scan_button = ttk.Button(
            buttons, text="Check for missing files", command=self._start_scan
        )

        self.result_list = ttk.Treeview(
            frame, columns=("path",), show="headings", height=6, selectmode="browse"
        )
        self.result_list.heading("path", text="Matching folders found on the selected drive — select one")
        self.result_list.column("path", anchor="w", width=820)
        self.result_list.grid(row=3, column=0, columnspan=3, sticky="nsew")
        self.result_list.bind("<<TreeviewSelect>>", self._on_result_selected)
        result_scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.result_list.yview)
        result_scrollbar.grid(row=3, column=3, sticky="ns")
        self.result_list.configure(yscrollcommand=result_scrollbar.set)

        ttk.Label(frame, textvariable=self.target_var, wraplength=820).grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(8, 5)
        )

        self.copy_option = ttk.Checkbutton(
            frame,
            text="Copy selected missing files from PC to SSD",
            variable=self.copy_selected_var,
            command=self._update_copy_button,
        )
        self.copy_option.grid(row=5, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.copy_button = ttk.Button(
            frame, text="Start selected copy", command=self._confirm_copy, state="disabled"
        )
        self.copy_button.grid(row=5, column=2, sticky="e", pady=(0, 6))
        self.copy_option.grid_remove()
        self.copy_button.grid_remove()

        ttk.Label(frame, textvariable=self.summary_var).grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(0, 6)
        )
        self.file_list = ttk.Treeview(frame, columns=("path",), show="headings", height=12)
        self.file_list.heading(
            "path", text="Missing files — Ctrl/Shift-click to select files for copying"
        )
        self.file_list.column("path", anchor="w", width=680)
        self.file_list.configure(selectmode="extended")
        self.file_list.grid(row=7, column=0, columnspan=3, sticky="nsew")
        self.file_list.bind("<<TreeviewSelect>>", self._update_copy_button)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.file_list.yview)
        scrollbar.grid(row=7, column=3, sticky="ns")
        self.file_list.configure(yscrollcommand=scrollbar.set)

        self.log = tk.Text(frame, height=5, wrap="word", state="disabled")
        self.log.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(10, 0))

    def _browse_source(self) -> None:
        selected = filedialog.askdirectory(title="Choose the folder on this PC")
        if selected:
            self.source_var.set(selected)

    def _refresh_drives(self) -> None:
        selected = self.drive_var.get()
        drive_roots = available_drive_roots()
        self.drive_combo.configure(values=drive_roots)
        new_selection = selected if selected in drive_roots else (drive_roots[0] if drive_roots else "")
        if selected != new_selection:
            self.drive_var.set(new_selection)
        else:
            self._on_inputs_changed()

    def _on_inputs_changed(self, *_args: object) -> None:
        self._clear_search_results()
        source_text = self.source_var.get().strip()
        folder_name = Path(source_text).name if source_text else ""
        if folder_name:
            self.target_var.set(f"Folder name to search for: {folder_name}")
        else:
            self.target_var.set("Enter a PC folder path to search for its final folder name.")
        self.summary_var.set("Inputs changed. Search the selected drive again.")
        self._clear_log()

    def _clear_sync_results(self) -> None:
        self.missing_files = ()
        self.displayed_files.clear()
        self.copy_selected_var.set(False)
        self.copy_option.grid_remove()
        self.copy_button.grid_remove()
        for item in self.file_list.get_children():
            self.file_list.delete(item)

    def _clear_search_results(self) -> None:
        self.search_results = ()
        self.displayed_results.clear()
        self.selected_folder = None
        self.scan_button.pack_forget()
        for item in self.result_list.get_children():
            self.result_list.delete(item)
        self._clear_sync_results()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for widget in (
            self.source_entry,
            self.source_button,
            self.drive_combo,
            self.refresh_button,
            self.search_button,
            self.scan_button,
            self.copy_option,
        ):
            widget.configure(state=state)
        if busy:
            self.result_list.state(["disabled"])
            self.file_list.state(["disabled"])
        else:
            self.result_list.state(["!disabled"])
            self.file_list.state(["!disabled"])
        self._update_copy_button()

    def _update_copy_button(self, _event: object | None = None) -> None:
        selected_count = len(self._selected_missing_files())
        can_copy = selected_count > 0 and self.copy_selected_var.get() and not self.busy
        self.copy_button.configure(text=f"Start selected copy ({selected_count})")
        self.copy_button.configure(state="normal" if can_copy else "disabled")

    def _selected_missing_files(self) -> tuple[Path, ...]:
        return tuple(
            self.displayed_files[item]
            for item in self.file_list.selection()
            if item in self.displayed_files
        )

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _append_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _start_search(self) -> None:
        if self.busy:
            return
        self._clear_log()
        self._clear_search_results()
        self.target_var.set("Searching for the matching folder...")
        self.summary_var.set("")
        source_text = self.source_var.get().strip()
        drive_text = self.drive_var.get().strip()
        if not source_text or not drive_text:
            message = "Enter the PC folder path and select the SSD drive."
            self.summary_var.set(message)
            self._append_log(message)
            messagebox.showerror(
                "Choose a PC folder and SSD drive",
                message,
                parent=self.root,
            )
            return
        folder_name = Path(source_text).name
        if not folder_name:
            message = "The PC path must point to a folder, not a drive root."
            self.summary_var.set(message)
            self._append_log(message)
            messagebox.showerror(
                "Choose a PC folder",
                message,
                parent=self.root,
            )
            return
        try:
            source = Path(source_text).expanduser().resolve(strict=True)
            if not source.is_dir():
                raise ValueError("The PC path must be an existing folder.")
            if drive_text not in available_drive_roots():
                raise ValueError("The selected drive is no longer available. Refresh the drive list.")
            drive_root = Path(drive_text).resolve(strict=True)
            if not drive_root.is_dir():
                raise ValueError("The selected SSD drive is not an available folder.")
        except (OSError, ValueError) as error:
            self.summary_var.set(f"Search could not start: {error}")
            self._append_log(str(error))
            messagebox.showerror("Cannot search SSD", str(error), parent=self.root)
            return

        self.summary_var.set(f"Searching {drive_root} for folders named '{folder_name}'...")
        self._set_busy(True)
        threading.Thread(
            target=self._search_worker, args=(drive_root, folder_name), daemon=True
        ).start()

    def _search_worker(self, drive_root: Path, folder_name: str) -> None:
        def report_progress(visited: int, current_folder: Path) -> None:
            self.events.put(("search_progress", (visited, current_folder)))

        try:
            result = find_matching_folders(drive_root, folder_name, report_progress)
            self.events.put(("search_done", result))
        except Exception as error:
            self.events.put(("error", f"SSD search failed: {error}"))

    def _show_search_results(self, result: FolderSearchResult) -> None:
        self._set_busy(False)
        self.search_results = result.matches
        for item in self.result_list.get_children():
            self.result_list.delete(item)
        for folder in result.matches:
            item = self.result_list.insert("", "end", values=(str(folder),))
            self.displayed_results[item] = folder

        self.summary_var.set(
            f"Search complete: {len(result.matches)} matching folder(s) found; "
            f"{result.visited_directories} folders checked."
        )
        self.target_var.set(
            "Select one matching SSD folder above to check its files."
            if result.matches
            else "No folder with that name was found on the selected drive."
        )
        if result.inaccessible_count:
            self._append_log(
                f"Could not inspect {result.inaccessible_count} folder(s); "
                "the search may be incomplete. First errors:"
            )
            for error in result.errors:
                self._append_log(f"SEARCH WARNING: {error}")
        if not result.matches:
            self._append_log("No matching folders were found on the selected drive.")
        elif not result.inaccessible_count:
            self._append_log(f"Found {len(result.matches)} matching folder(s). Select one to continue.")

    def _on_result_selected(self, _event: object | None = None) -> None:
        if self.busy:
            return
        selection = self.result_list.selection()
        self._clear_sync_results()
        if not selection or selection[0] not in self.displayed_results:
            self.selected_folder = None
            self.scan_button.pack_forget()
            return

        self.selected_folder = self.displayed_results[selection[0]]
        self.target_var.set(f"Selected SSD folder: {self.selected_folder}")
        self.summary_var.set("Selected folder. Check for missing files when ready.")
        self.scan_button.pack(side="left", padx=(8, 0))

    def _start_scan(self) -> None:
        if self.busy:
            return
        if self.selected_folder is None:
            messagebox.showerror(
                "Select an SSD folder first",
                "Search the drive and select one matching folder before checking files.",
                parent=self.root,
            )
            return
        if not self.source_var.get().strip():
            messagebox.showerror(
                "Choose a PC folder", "Enter the PC folder path.", parent=self.root
            )
            return
        try:
            source, destination = validate_paths(
                Path(self.source_var.get().strip()), self.selected_folder
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Cannot scan folders", str(error), parent=self.root)
            return

        self._clear_sync_results()
        self.summary_var.set("Scanning folders...")
        self._set_busy(True)
        threading.Thread(
            target=self._scan_worker, args=(source, destination), daemon=True
        ).start()

    def _scan_worker(self, source: Path, destination: Path) -> None:
        try:
            plan = scan_missing_files(source, destination)
            self.events.put(("scan_done", plan))
        except Exception as error:
            self.events.put(("error", f"Scan failed: {error}"))

    def _confirm_copy(self) -> None:
        selected_files = self._selected_missing_files()
        if (
            self.busy
            or not selected_files
            or not self.copy_selected_var.get()
            or self.selected_folder is None
        ):
            return
        destination = self.selected_folder
        confirmed = messagebox.askyesno(
            "Copy missing files",
            f"Copy the {len(selected_files)} selected file(s) to:\n{destination}\n\n"
            "Files already on the SSD will not be overwritten.",
            parent=self.root,
        )
        if not confirmed:
            return

        try:
            source, checked_destination = validate_paths(
                Path(self.source_var.get().strip()), destination
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Cannot copy files", str(error), parent=self.root)
            return

        files = selected_files
        self._set_busy(True)
        self.summary_var.set(f"Copying {len(files)} file(s)...")
        threading.Thread(
            target=self._copy_worker, args=(source, checked_destination, files), daemon=True
        ).start()

    def _copy_worker(self, source: Path, destination: Path, files: tuple[Path, ...]) -> None:
        def report_progress(index: int, total: int, relative_path: Path) -> None:
            self.events.put(("progress", (index, total, relative_path)))

        try:
            result = copy_missing_files(source, destination, files, report_progress)
            self.events.put(("copy_done", result))
        except Exception as error:
            self.events.put(("error", f"Copy failed: {error}"))

    def _process_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "search_progress":
                    visited, current_folder = payload
                    self.summary_var.set(
                        f"Searching drive... checked {visited} folders. Current: {current_folder}"
                    )
                elif event == "search_done":
                    result = payload
                    assert isinstance(result, FolderSearchResult)
                    self._show_search_results(result)
                elif event == "scan_done":
                    plan = payload
                    assert isinstance(plan, SyncPlan)
                    self._show_scan_results(plan)
                elif event == "progress":
                    index, total, relative_path = payload
                    self.summary_var.set(f"Copying file {index} of {total}: {relative_path}")
                elif event == "copy_done":
                    copied, skipped, errors = payload
                    self._set_busy(False)
                    self.missing_files = ()
                    self.copy_selected_var.set(False)
                    self.copy_option.grid_remove()
                    self.copy_button.grid_remove()
                    for item in self.file_list.get_children():
                        self.file_list.delete(item)
                    self.summary_var.set(
                        f"Copy complete: {copied} copied, {skipped} already present, {len(errors)} error(s)."
                    )
                    self._append_log(self.summary_var.get())
                    for error in errors:
                        self._append_log(f"ERROR: {error}")
                    if errors:
                        messagebox.showwarning(
                            "Copy completed with errors",
                            f"{copied} file(s) copied; {len(errors)} file(s) could not be copied. "
                            "See the log for details.",
                            parent=self.root,
                        )
                    self._start_scan()
                elif event == "error":
                    self._set_busy(False)
                    self.summary_var.set(str(payload))
                    self._append_log(str(payload))
                    messagebox.showerror("Folder sync error", str(payload), parent=self.root)
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    def _show_scan_results(self, plan: SyncPlan) -> None:
        self._set_busy(False)
        self.missing_files = plan.missing
        self.displayed_files.clear()
        for item in self.file_list.get_children():
            self.file_list.delete(item)
        for relative_path in plan.missing[: self.MAX_DISPLAY_ROWS]:
            item = self.file_list.insert("", "end", values=(str(relative_path),))
            self.displayed_files[item] = relative_path
        more = max(0, len(plan.missing) - self.MAX_DISPLAY_ROWS)
        self.summary_var.set(
            f"{len(plan.missing)} missing file(s), {len(plan.conflicts)} conflict(s), "
            f"{plan.skipped_symlinks} symbolic link(s) skipped."
        )
        if plan.missing:
            self.copy_option.grid()
            self.copy_button.grid()
            self._update_copy_button()
        if more:
            self._append_log(f"Only the first {self.MAX_DISPLAY_ROWS} missing paths are shown ({more} more).")
        for conflict in plan.conflicts:
            self._append_log(f"CONFLICT: {conflict}")
        if plan.skipped_symlinks:
            self._append_log(f"Skipped {plan.skipped_symlinks} symbolic link(s).")
        if not plan.missing and not plan.conflicts:
            self._append_log("All regular files in the source folder are already on the SSD.")


def main() -> None:
    root = tk.Tk()
    FolderSyncApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
