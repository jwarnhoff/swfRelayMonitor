"""The small dialogs the monitor needs besides the standard ones."""

import os
import tkinter as tk
from tkinter import filedialog, ttk

import relay_create
import relay_folders as rf
import relay_launch as rl
import relay_preflight as pf

ERROR_FG = "#d93025"
HINT_FG = "#5f6368"
SESSION_HINT = ("Leave empty for a new Claude session. Fill in only to connect a session that "
                "already exists.")


class _Dialog(tk.Toplevel):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.bind("<Escape>", lambda e: self.destroy())
        self.body = ttk.Frame(self, padding=12)
        self.body.grid()

    def _field(self, row, label, variable, hint):
        ttk.Label(self.body, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        entry = ttk.Entry(self.body, textvariable=variable, width=52)
        entry.grid(row=row, column=1, sticky="ew")
        ttk.Label(self.body, text=hint, foreground=HINT_FG, wraplength=330).grid(
            row=row + 1, column=1, columnspan=2, sticky="w", pady=(0, 8))
        return entry

    def _form_end(self, row, text, command):
        """An error line, then the main button and Cancel. Returns the main button."""
        self.error = ttk.Label(self.body, text="", foreground=ERROR_FG, wraplength=430)
        self.error.grid(row=row, column=0, columnspan=3, sticky="w", pady=(4, 0))
        buttons = ttk.Frame(self.body)
        buttons.grid(row=row + 1, column=0, columnspan=3, sticky="e", pady=(8, 0))
        button = ttk.Button(buttons, text=text, command=command)
        button.grid(row=0, column=0, padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=self.destroy).grid(row=0, column=1)
        self.bind("<Return>", lambda e: command())
        return button

    def run(self):
        """Show the dialog and wait until it's closed."""
        self.transient(self.master)
        self.geometry(f"+{self.master.winfo_rootx() + 40}+{self.master.winfo_rooty() + 40}")
        self.wait_visibility()
        self.grab_set()
        self.wait_window()


class NewSessionDialog(_Dialog):
    """Three fields. Create calls create(folder, session name or '', work folder).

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
        self.browse_button = ttk.Button(self.body, text="Browse…", command=self._browse)
        self.browse_button.grid(row=4, column=2, padx=(6, 0))
        # The branch of the folder that was picked, or what's wrong with it.
        self.folder_result = ttk.Label(self.body, text="", wraplength=330)
        self.folder_result.grid(row=6, column=1, columnspan=2, sticky="w")
        # It's about the folder that was picked, so not about one that's typed after that.
        self.work_folder.trace_add("write", lambda *_: self.folder_result.configure(text=""))
        self.create_button = self._form_end(7, "Create", self._on_create)
        entry.focus_set()

    def _browse(self):
        folder = filedialog.askdirectory(parent=self, title="Work folder", mustexist=True,
                                         initialdir=self.work_folder.get() or self._initial_dir)
        if folder:
            folder = os.path.normpath(folder)
            self.work_folder.set(folder)
            problem = rf.checkout_problem(folder)
            self.folder_result.configure(text=problem or f"Branch: {pf.branch(folder)}",
                                         foreground=ERROR_FG if problem else "")

    def _on_create(self):
        work_folder = self.work_folder.get().strip()
        result = self._create(self.folder.get().strip(), self.session_name.get().strip(),
                              os.path.normpath(work_folder) if work_folder else "")
        if result is True:
            self.destroy()
        else:
            self.error.configure(text=result)


class ArchitectDialog(_Dialog):
    """Set up a project's architect. Calls save(name, prompt file, mode).

    save returns None when it's done, which closes the dialog, or a problem to show.
    """

    def __init__(self, parent, project, save):
        super().__init__(parent, "Set up architect")
        self._save = save
        self._initial_dir = project.repo_dir
        self.name = tk.StringVar(self, project.architect_name)
        self.prompt_file = tk.StringVar(self, project.architect_prompt_file)
        self.mode = tk.StringVar(self, project.architect_mode)
        entry = self._field(0, "Name", self.name, "The session's name in Claude Code.")
        self._field(2, "Prompt file", self.prompt_file,
                    "Optional. A text file with standing instructions.")
        ttk.Button(self.body, text="Browse…", command=self._browse).grid(
            row=2, column=2, padx=(6, 0))
        ttk.Label(self.body, text="Permission mode").grid(row=4, column=0, sticky="w",
                                                          padx=(0, 8))
        ttk.Combobox(self.body, textvariable=self.mode, values=rl.PERMISSION_MODES,
                     state="readonly", width=16).grid(row=4, column=1, sticky="w")
        self.save_button = self._form_end(5, "Set up architect", self._on_save)
        entry.focus_set()

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title="Prompt file",
                                          initialdir=self._initial_dir)
        if path:
            self.prompt_file.set(os.path.normpath(path))

    def _on_save(self):
        problem = self._save(self.name.get().strip(), self.prompt_file.get().strip(),
                             self.mode.get())
        if problem is None:
            self.destroy()
        else:
            self.error.configure(text=problem)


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
