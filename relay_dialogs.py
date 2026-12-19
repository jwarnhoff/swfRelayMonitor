"""The two small dialogs the monitor needs besides the standard ones."""

import os
import tkinter as tk
from tkinter import filedialog, ttk

import relay_create

ERROR_FG = "#d93025"
HINT_FG = "#5f6368"
SESSION_HINT = ("Start the session first. Name it with /rename, or copy the ID that `claude` "
                "prints when you exit.")


class _Dialog(tk.Toplevel):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.bind("<Escape>", lambda e: self.destroy())
        self.body = ttk.Frame(self, padding=12)
        self.body.grid()

    def run(self):
        """Show the dialog and wait until it's closed."""
        self.transient(self.master)
        self.geometry(f"+{self.master.winfo_rootx() + 40}+{self.master.winfo_rooty() + 40}")
        self.wait_visibility()
        self.grab_set()
        self.wait_window()


class NewSessionDialog(_Dialog):
    """Three fields. Create calls create(folder, session name, work folder).

    create returns True when it's done, which closes the dialog, or the text of a
    problem to show ('' for none), which leaves it open.
    """

    def __init__(self, parent, initial_dir, create):
        super().__init__(parent, "New session")
        self._initial_dir = initial_dir
        self._create = create
        self.folder = tk.StringVar(self)
        self.session_name = tk.StringVar(self)
        self.work_folder = tk.StringVar(self)
        entry = self._field(0, "Folder name", self.folder,
                            f"For example _docs_session. It {relay_create.SESSION_FOLDER_RULE}.")
        self._field(2, "Session name or ID", self.session_name, SESSION_HINT)
        self._field(4, "Work folder", self.work_folder, "The folder the session runs in.")
        ttk.Button(self.body, text="Browse…", command=self._browse).grid(
            row=4, column=2, padx=(6, 0))

        self.error = ttk.Label(self.body, text="", foreground=ERROR_FG, wraplength=430)
        self.error.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))
        buttons = ttk.Frame(self.body)
        buttons.grid(row=7, column=0, columnspan=3, sticky="e", pady=(8, 0))
        self.create_button = ttk.Button(buttons, text="Create", command=self._on_create)
        self.create_button.grid(row=0, column=0, padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self.destroy).grid(row=0, column=1)
        self.bind("<Return>", lambda e: self._on_create())
        entry.focus_set()

    def _field(self, row, label, variable, hint):
        ttk.Label(self.body, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        entry = ttk.Entry(self.body, textvariable=variable, width=52)
        entry.grid(row=row, column=1, sticky="ew")
        ttk.Label(self.body, text=hint, foreground=HINT_FG, wraplength=330).grid(
            row=row + 1, column=1, columnspan=2, sticky="w", pady=(0, 8))
        return entry

    def _browse(self):
        folder = filedialog.askdirectory(parent=self, title="Work folder", mustexist=True,
                                         initialdir=self.work_folder.get() or self._initial_dir)
        if folder:
            self.work_folder.set(os.path.normpath(folder))

    def _on_create(self):
        work_folder = self.work_folder.get().strip()
        result = self._create(self.folder.get().strip(), self.session_name.get().strip(),
                              os.path.normpath(work_folder) if work_folder else "")
        if result is True:
            self.destroy()
        else:
            self.error.configure(text=result)


class LineDialog(_Dialog):
    """Some text, and one line with a Copy button."""

    def __init__(self, parent, title, text, line):
        super().__init__(parent, title)
        self._line = line
        ttk.Label(self.body, text=text, wraplength=560).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        entry = ttk.Entry(self.body, width=80)
        entry.insert(0, line)
        entry.configure(state="readonly")
        entry.grid(row=1, column=0, columnspan=2, sticky="ew")
        self._copy_button = ttk.Button(self.body, text="Copy", command=self._copy)
        self._copy_button.grid(row=2, column=0, sticky="e", pady=(8, 0), padx=(0, 6))
        ttk.Button(self.body, text="Close", command=self.destroy).grid(
            row=2, column=1, pady=(8, 0))
        self.body.columnconfigure(0, weight=1)

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self._line)
        self._copy_button.configure(text="Copied")


def show_line(parent, title, text, line):
    LineDialog(parent, title, text, line).run()
