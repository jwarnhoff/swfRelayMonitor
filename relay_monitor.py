"""Relay Monitor: a small window over a project's relay folder.

Shows, for each session, the latest message in each direction, its status,
how many messages are 'new', and a calm "quiet Nh" marker when a builder
picked up its message but hasn't reported back for a while. Rings the
system bell (once per message) when a new stop report lands in a
to_architect folder. A Start button per session opens its builder in a
window for one round of work; the row shows how the run is going, and the panel
below the table shows the waiting job before you start it. The window never takes
focus.

It can switch between projects, each with its own relay, and open a project's
architect session. It only writes to a relay or project when you create a new relay
or a new session, or give an expired session a new ID (see relay_create.py).

Start with relay_monitor.bat (pythonw, no console).
"""

import os
import time
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, font, messagebox, simpledialog, ttk

import relay_core as rc
import relay_create
import relay_dialogs as dialogs
import relay_env
import relay_folders as rf
import relay_launch as rl
import relay_preflight as pf
import relay_projects as rp

# The tool's own files are next to this script, wherever it's started from.
TOOL_DIR = Path(__file__).resolve().parent
ENV_PATH = TOOL_DIR / ".env"
SETTINGS_PATH = TOOL_DIR / "settings.json"
LAUNCH_LOG_PATH = TOOL_DIR / "launch_log.txt"
LOGS_DIR = TOOL_DIR / "logs"  # one file per run
PROJECTS_PATH = TOOL_DIR / "projects.json"
SESSIONS_PATH = TOOL_DIR / "sessions_started.json"

DOT_IDLE = "#9aa0a6"
DOT_BLINK = "#1e9e48"
DOT_ERROR = "#d93025"
HIGHLIGHT = "#ffe08a"
QUIET_BG = "#d6e4f2"  # calm blue for the quiet marker, unlike the amber highlight
QUIET_FG = "#2f5478"
TOOLTIP_BG = "#ffffe1"
RUN_FG = "#202124"
RUN_FAILED_FG = DOT_ERROR
SELECT_BG = "#dbe7fb"  # the selected row, where a cell has no colour of its own
MUTED_FG = "#5f6368"

# Table colours: the to_architect group is a slightly darker grey than to_builder.
TABLE_BG = "#ffffff"
SESSION_HEAD_BG = "#e6e6e6"
ARCH_HEAD_BG = "#c9c9c9"
ARCH_BG = "#dedede"
BLDR_HEAD_BG = "#e2e2e2"
BLDR_BG = "#f3f3f3"

# (group name, header colour, cell colour) for the two folder groups.
GROUPS = (("to_architect", ARCH_HEAD_BG, ARCH_BG), ("to_builder", BLDR_HEAD_BG, BLDR_BG))
# (heading, minimum width) of the four columns in each group.
SUBCOLUMNS = (("#", 60), ("received", 95), ("status", 55), ("new", 40))
SESSION_MIN_WIDTH = 170
QUIET_HEAD_BG = "#e6e6e6"
QUIET_MIN_WIDTH = 70
QUIET_COL = 1 + len(GROUPS) * len(SUBCOLUMNS)  # after both groups
RUN_COL = QUIET_COL + 1
RUN_MIN_WIDTH = 130
START_COL, LOG_COL, STOP_COL = range(RUN_COL + 1, RUN_COL + 4)  # the buttons, last
WATCH_MS = 1000  # how often to look whether a run has ended
REMINDER = ("Make sure this session isn't open anywhere else (your editor or another "
            "terminal).")
GROUP_GAP = 3  # white gap before each group, so the groups read as blocks


def fmt_received(created):
    if created is None:
        return "?"
    return time.strftime("%d %b %H:%M", time.localtime(created))


def relay_problem(project, env_path, projects_path):
    """What's wrong with the current project's relay folder and how to fix it, or None."""
    if project and os.path.isdir(project.relay_dir):
        return None
    if project and not project.from_env:
        return (f"The relay folder of {project.name} doesn't exist: {project.relay_dir}\n"
                f"Correct its relay_dir in {projects_path}")
    problem = (f"The relay folder doesn't exist: {project.relay_dir}" if project
               else "The relay folder isn't set.")
    return (f"{problem}\nUse Add existing relay or New relay above. Or copy .env.example to "
            f".env (if you haven't yet) and set RELAY_DIR in it. Both are in {env_path.parent}")


def folder_cells(info):
    if info is None:  # session has no such folder
        return ("—", "", "", "")
    if info.latest_number is None:  # folder is empty
        return ("—", "", "", str(info.new_count))
    return ("#" + info.latest_number, fmt_received(info.latest_created),
            info.latest_status, str(info.new_count))


class Tooltip:
    """Shows text under a widget while the pointer is over it. Never takes focus."""

    def __init__(self, widget):
        self.text = ""  # nothing is shown while this is empty
        self._widget = widget
        self._window = None
        widget.bind("<Enter>", self._show)
        widget.bind("<Leave>", self._hide)

    def _show(self, _event):
        self._hide()
        if not self.text:
            return
        # A child of the widget, so it goes away if the row does.
        self._window = tk.Toplevel(self._widget)
        self._window.wm_overrideredirect(True)
        self._window.wm_attributes("-topmost", True)
        label = tk.Label(self._window, text=self.text, bg=TOOLTIP_BG, relief="solid",
                         borderwidth=1, padx=6, pady=3, justify="left", wraplength=360)
        label.pack()
        # Right-aligned with the widget: the buttons are at the window's right edge.
        x = self._widget.winfo_rootx() + self._widget.winfo_width() - label.winfo_reqwidth()
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 2
        self._window.wm_geometry(f"+{x}+{y}")

    def _hide(self, _event=None):
        if self._window is not None:
            self._window.destroy()
            self._window = None


class RelayMonitor:
    def __init__(self, root, settings_path=SETTINGS_PATH, env_path=ENV_PATH,
                 projects_path=PROJECTS_PATH, sessions_path=SESSIONS_PATH, launcher=None):
        self.root = root
        self.projects_path = Path(projects_path)
        self.env_path = Path(env_path)
        self.settings_path = Path(settings_path)
        self.settings = rc.load_settings(self.settings_path)
        self._announcers = {}  # relay folder -> its Announcer
        self._after_id = None
        self.launcher = launcher or rl.Launcher(LAUNCH_LOG_PATH, LOGS_DIR)
        self.started = rl.StartedSessions(sessions_path)
        self._project = None  # the rp.Project being shown
        self._relay_dir = ""  # its relay folder
        self._sessions = []  # last scan, so a new quiet setting shows at once
        self._mode = ""  # permission mode for runs, from the last check
        self._auto_answer = ""  # the AUTO_ANSWER setting, from the last check
        self._states = {}  # session folder name -> STATE.md fields, from the last scan
        self._folder_problems = {}  # session folder name -> what's wrong with its work folder
        self._folder_notes = []  # what the work-folder check had to skip
        self._selected = None  # session folder name of the row that was clicked
        self._expired = None  # the folder name Start fresh is offered for

        root.title("Relay Monitor")
        root.geometry("1090x540")
        root.minsize(470, 330)
        root.report_callback_exception = self._on_tk_error
        self._build()

        self.check()
        self._schedule()

    # ------------------------------------------------------------ layout

    def _build(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)

        self._build_project_bar(root)
        bar = ttk.Frame(root, padding=(6, 4))
        bar.grid(row=1, column=0, sticky="ew")
        bar.columnconfigure(2, weight=1)

        self.dot = tk.Canvas(bar, width=14, height=14, highlightthickness=0)
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill=DOT_IDLE, outline="")
        self.dot.grid(row=0, column=0, padx=(0, 6))

        self.last_check = ttk.Label(bar, text="Last check: --:--:--")
        self.last_check.grid(row=0, column=1, sticky="w")

        ttk.Label(bar, text="Every").grid(row=0, column=3, padx=(8, 3))
        self.interval_var = tk.StringVar(value=str(self.settings["interval_seconds"]))
        spin = ttk.Spinbox(bar, from_=rc.INTERVAL_MIN, to=rc.INTERVAL_MAX, increment=5,
                           width=4, textvariable=self.interval_var,
                           command=self._apply_interval)
        spin.grid(row=0, column=4)
        for event in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            spin.bind(event, lambda e: self._apply_interval())
        ttk.Label(bar, text="s").grid(row=0, column=5, padx=(2, 8))

        ttk.Label(bar, text="Quiet after").grid(row=0, column=6, padx=(0, 3))
        self.quiet_var = tk.StringVar(value=str(self.settings["quiet_hours"]))
        quiet_spin = ttk.Spinbox(bar, from_=rc.QUIET_MIN, to=rc.QUIET_MAX, increment=1,
                                 width=3, textvariable=self.quiet_var,
                                 command=self._apply_quiet_hours)
        quiet_spin.grid(row=0, column=7)
        for event in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            quiet_spin.bind(event, lambda e: self._apply_quiet_hours())
        ttk.Label(bar, text="h").grid(row=0, column=8, padx=(2, 8))

        ttk.Button(bar, text="Check now", command=self.check_now).grid(row=0, column=9)

        table = ttk.Frame(root)
        table.grid(row=2, column=0, sticky="nsew", padx=6)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)

        # A grid of cells on a scrollable canvas (a Treeview can't colour columns).
        self.canvas = tk.Canvas(table, bg=TABLE_BG, height=60, highlightthickness=1,
                                highlightbackground="#b8b8b8", yscrollincrement=20)
        vsb = ttk.Scrollbar(table, orient="vertical", command=self.canvas.yview)
        hsb = ttk.Scrollbar(table, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        self.cells = tk.Frame(self.canvas, bg=TABLE_BG)
        self.canvas.create_window((0, 0), window=self.cells, anchor="nw")
        self.cells.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=(0, 0, self.cells.winfo_reqwidth(), self.cells.winfo_reqheight())))
        root.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))

        heading = "TkHeadingFont"
        self._cell(0, 0, "Session", SESSION_HEAD_BG, font=heading, anchor="w", rowspan=2)
        self.cells.columnconfigure(0, minsize=SESSION_MIN_WIDTH)
        for g, (name, head_bg, _) in enumerate(GROUPS):
            first = 1 + g * len(SUBCOLUMNS)
            self._cell(0, first, name, head_bg, font=heading, columnspan=len(SUBCOLUMNS))
            for i, (sub, width) in enumerate(SUBCOLUMNS):
                self._cell(1, first + i, sub, head_bg)
                self.cells.columnconfigure(first + i, minsize=width)
        self._cell(0, QUIET_COL, "quiet", QUIET_HEAD_BG, font=heading, rowspan=2)
        self.cells.columnconfigure(QUIET_COL, minsize=QUIET_MIN_WIDTH)
        self._cell(0, RUN_COL, "run", QUIET_HEAD_BG, font=heading, rowspan=2)
        self.cells.columnconfigure(RUN_COL, minsize=RUN_MIN_WIDTH)
        self._cell(0, START_COL, "", QUIET_HEAD_BG, rowspan=2, columnspan=3)
        self._rows = []  # one list of cell Labels per session row
        self._buttons = []  # one Start button per session row
        self._log_buttons = []
        self._stop_buttons = []
        self._tooltips = []  # one per Start button: why it's disabled

        self._build_preflight(root)
        self.message = ttk.Label(root, text="", foreground=DOT_ERROR, padding=(6, 2))
        self.message.grid(row=4, column=0, sticky="ew")
        self.message.bind("<Configure>", lambda e: self.message.configure(
            wraplength=max(100, e.width - 12)))

    def _build_project_bar(self, root):
        bar = ttk.Frame(root, padding=(6, 4, 6, 0))
        bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(bar, text="Project").grid(row=0, column=0, padx=(0, 4))
        self.project_box = ttk.Combobox(bar, state="readonly", width=24)
        self.project_box.grid(row=0, column=1, padx=(0, 8))
        self.project_box.bind("<<ComboboxSelected>>", self._on_project_selected)
        # Scrolling over the box must not switch projects.
        self.project_box.bind("<MouseWheel>", lambda e: "break")
        for i, (text, command) in enumerate((
                ("Add existing relay…", self._add_existing_relay),
                ("New relay…", self._new_relay),
                ("New session…", self._new_session))):
            ttk.Button(bar, text=text, command=command).grid(row=0, column=2 + i, padx=(0, 4))
        self.architect_button = ttk.Button(bar, text="Architect", width=17,
                                           command=self._open_architect)
        self.architect_button.grid(row=0, column=5, padx=(8, 0))
        self.architect_tooltip = Tooltip(self.architect_button)

    def _build_preflight(self, root):
        """The panel below the table: the selected row's job, before it's started."""
        panel = ttk.LabelFrame(root, text="Pre-flight", padding=(8, 4))
        panel.grid(row=3, column=0, sticky="ew", padx=6, pady=(6, 0))
        panel.columnconfigure(0, weight=1)
        self.job_label = ttk.Label(panel, text="")
        self.job_label.grid(row=0, column=0, columnspan=2, sticky="w")
        self.job_body = tk.Text(panel, height=8, wrap="word", font="TkDefaultFont", padx=6,
                                pady=4, state="disabled", relief="solid", borderwidth=1)
        self.job_body.grid(row=1, column=0, sticky="ew", pady=4)
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.job_body.yview)
        scrollbar.grid(row=1, column=1, sticky="ns", pady=4)
        self.job_body.configure(yscrollcommand=scrollbar.set)
        self.job_body.bind("<MouseWheel>", self._scroll_body)
        self.details_label = ttk.Label(panel, text="", justify="left")
        self.details_label.grid(row=2, column=0, columnspan=2, sticky="w")
        self.folder_label = ttk.Label(panel, text="", foreground=DOT_ERROR)
        self.folder_label.grid(row=3, column=0, columnspan=2, sticky="ew")
        self.folder_label.grid_remove()  # only shown for a work folder with a problem
        self.folder_label.bind("<Configure>", lambda e: self.folder_label.configure(
            wraplength=max(100, e.width)))
        self.reminder_label = ttk.Label(panel, text=REMINDER, foreground=MUTED_FG)
        self.reminder_label.grid(row=4, column=0, columnspan=2, sticky="w")
        self.fresh_button = ttk.Button(panel, text="Start fresh", command=self._start_fresh)
        self.fresh_button.grid(row=5, column=0, sticky="w", pady=(4, 0))
        self.fresh_button.grid_remove()  # only shown for a session that no longer exists
        self._font = font.nametofont("TkDefaultFont", root=root)
        self._bold_font = self._font.copy()
        self._bold_font.configure(weight="bold")

    def _scroll_body(self, event):
        self.job_body.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"  # don't scroll the table too

    def _cell(self, row, col, text, bg, font=None, anchor="center", rowspan=1, columnspan=1):
        label = tk.Label(self.cells, text=text, bg=bg, anchor=anchor, padx=6, pady=2)
        if font:
            label.configure(font=font)
        gap = GROUP_GAP if (col - 1) % len(SUBCOLUMNS) == 0 and col > 0 else 0
        label.grid(row=row, column=col, rowspan=rowspan, columnspan=columnspan,
                   sticky="nsew", padx=(gap, 0))
        return label

    @staticmethod
    def _cell_bg(col, arch_new, quiet, selected):
        """Session and to_architect cells turn amber when there's a new stop report.

        The quiet cell turns calm blue when the session has gone quiet.
        """
        plain = SELECT_BG if selected else TABLE_BG
        if col == 0:
            return HIGHLIGHT if arch_new else plain
        if col <= len(SUBCOLUMNS):
            return HIGHLIGHT if arch_new else ARCH_BG
        if col == QUIET_COL:
            return QUIET_BG if quiet is not None else plain
        if col == RUN_COL:
            return plain
        return BLDR_BG

    # ------------------------------------------------------------ checking

    def check(self):
        """One read-only pass over the current project's relay. Never raises."""
        now = time.strftime("%H:%M:%S")
        self.last_check.configure(text=f"Last check: {now}")
        # Read every time, so changed settings take effect without a restart.
        registry_problem = self._load_projects()
        relay_dir = self._project.relay_dir if self._project else ""
        if relay_dir != self._relay_dir:  # never leave another project's rows behind
            self._relay_dir = relay_dir
            self._sessions, self._states = [], {}
            self._selected = None
            self._fill_table([])
        self._update_architect_button()
        problem = relay_problem(self._project, self.env_path, self.projects_path)
        if problem:
            self._show_error("\n".join(filter(None, (registry_problem, problem))))
            return
        try:
            sessions = rc.scan_relay(relay_dir)
        except OSError as exc:
            self._show_error(f"Can't read relay folder: {exc.strerror or exc}")
            return
        except Exception as exc:  # never crash the window
            self._show_error(f"Check failed: {exc}")
            return

        self.message.configure(text="")
        self._blink()
        self._mode = relay_env.permission_mode(self.env_path)
        self._auto_answer = relay_env.auto_answer(self.env_path)
        self._sessions = sessions
        self._states = {session.name: self._read_state(session.name) for session in sessions}
        self._check_folders()
        self._fill_table(sessions)
        if registry_problem:
            self._show_message(registry_problem)
        if self._announcers.setdefault(relay_dir, rc.Announcer()).check(sessions):
            self.root.bell()

    def check_now(self):
        self.check()
        self._schedule()

    def _schedule(self):
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
        self._after_id = self.root.after(self.settings["interval_seconds"] * 1000, self._tick)

    def _tick(self):
        self._after_id = None
        self.check()
        self._schedule()

    def _fill_table(self, sessions):
        ncols = RUN_COL + 1
        now = time.time()
        while len(self._rows) > len(sessions):
            for label in self._rows.pop():
                label.destroy()
            for buttons in (self._buttons, self._log_buttons, self._stop_buttons):
                buttons.pop().destroy()
            self._tooltips.pop()
        while len(self._rows) < len(sessions):
            row = 2 + len(self._rows)
            self._rows.append([self._cell(row, col, "", TABLE_BG,
                                          anchor="w" if col == 0 else "center")
                               for col in range(ncols)])
            for label in self._rows[-1]:
                label.bind("<Button-1>", lambda e, i=len(self._rows) - 1: self._select(i))
            self._add_buttons(row)
        selected = self._selected_index(sessions)
        for i, (labels, session) in enumerate(zip(self._rows, sessions)):
            run = self.launcher.run_for(self._key(session.name))
            waiting = self._waiting(session)
            run_state, run_text = rl.job_state(run, waiting and waiting[0])
            problem = self._start_problem(session)
            self._enable(self._buttons[i], not problem)
            self._tooltips[i].text = problem or ""
            self._enable(self._log_buttons[i], self._newest_log(session.name) is not None)
            self._enable(self._stop_buttons[i], run_state == "Running")
            arch = session.folders["to_architect"]
            arch_new = arch is not None and arch.new_count > 0
            quiet = rc.quiet_hours(session, self.settings["quiet_hours"], now)
            values = ((session.name,) + folder_cells(arch)
                      + folder_cells(session.folders["to_builder"])
                      + ("" if quiet is None else f"quiet {quiet}h",
                         run_text))
            for col, (label, value) in enumerate(zip(labels, values)):
                label.configure(text=value, bg=self._cell_bg(col, arch_new, quiet, i == selected))
                if col == QUIET_COL:
                    label.configure(fg=QUIET_FG)
                elif col == RUN_COL:
                    label.configure(fg=RUN_FAILED_FG if run_state == "Failed" else RUN_FG)
            labels[0].configure(font=self._bold_font if i == selected else self._font)
        self._show_preflight(sessions[selected] if sessions else None)
        if not sessions:
            self.message.configure(text="No sessions found in the relay folder.",
                                   foreground="")

    # ------------------------------------------------------------ pre-flight

    @staticmethod
    def _waiting(session):
        """(number, file name) of the job waiting for this session, or None."""
        builder = session.folders.get("to_builder")
        return builder.waiting if builder else None

    def _selected_index(self, sessions):
        """The clicked row. Otherwise the first with a waiting job, or else the first."""
        for i, session in enumerate(sessions):
            if session.name == self._selected:
                return i
        return next((i for i, s in enumerate(sessions) if self._waiting(s)), 0)

    def _select(self, index):
        self._selected = self._sessions[index].name
        self._fill_table(self._sessions)

    def _show_preflight(self, session):
        self._expired = session and self._expired_id(session.name) and session.name
        if self._expired:
            self.fresh_button.grid()
        else:
            self.fresh_button.grid_remove()
        folder_problem = session and self._folder_problems.get(session.name)
        self.folder_label.configure(text=folder_problem or "")
        if folder_problem:
            self.folder_label.grid()
        else:
            self.folder_label.grid_remove()
        if session is None:
            self._set_preflight("No session selected", "", "")
            return
        waiting = self._waiting(session)
        job = None
        title = "Nothing waiting"
        if waiting:
            number, filename = waiting
            job = pf.read_job(os.path.join(self._relay_dir, session.name, "to_builder", filename))
            title = pf.job_line(number, job) if job else f"#{number} can't be read"
        work_folder = (self._states.get(session.name) or {}).get("work_folder")
        details = [f"Where: {work_folder}   (branch: {pf.branch(work_folder)})" if work_folder
                   else f"Where: no work_folder in {rl.STATE_FILE}"]
        if job and job.header.get("tools"):
            details.append(f"Tools: {job.header['tools']}")
        allowed = "" if self._mode in rl.PERMISSION_MODES else " (not allowed)"
        details.append(f"Mode: {self._mode}{allowed}")
        allowed = "" if self._auto_answer in rl.AUTO_ANSWER_VALUES else " (not allowed)"
        details.append(f"Auto-answer: {self._auto_answer}{allowed}")
        details += self._folder_notes
        self._set_preflight(f"{session.name}: {title}", job.body if job else "",
                            "\n".join(details))

    def _set_preflight(self, title, body, details):
        self.job_label.configure(text=title)
        self.details_label.configure(text=details)
        if body != self.job_body.get("1.0", "end-1c"):  # otherwise keep the scroll position
            self.job_body.configure(state="normal")
            self.job_body.delete("1.0", "end")
            self.job_body.insert("1.0", body)
            self.job_body.configure(state="disabled")

    # ------------------------------------------------------------ projects

    def _load_projects(self):
        """Read the project list again. Returns what's wrong with projects.json, or None."""
        projects, problem = rp.load_projects(self.projects_path, self.env_path)
        wanted = self.settings.get("project")
        self._project = next((p for p in projects if p.name == wanted),
                             projects[0] if projects else None)
        self.project_box.configure(values=[p.name for p in projects])
        self.project_box.set(self._project.name if self._project else "")
        return problem

    def _on_project_selected(self, _event):
        self.project_box.selection_clear()
        self._switch_to(self.project_box.get())

    def _switch_to(self, name):
        self.settings["project"] = name
        saved = rc.save_settings(self.settings_path, self.settings)
        self.check_now()
        if not saved:
            self._show_message("Couldn't save settings.json")

    def _add_existing_relay(self):
        folder = filedialog.askdirectory(parent=self.root, mustexist=True,
                                         title="Choose a relay folder")
        if not folder:
            return
        relay = rp.find_relay(folder)
        if relay is None:
            messagebox.showerror(
                "Add existing relay", f"{os.path.normpath(folder)} isn't a relay. It has no "
                "ROUTING.md and no session folder (one with to_architect or to_builder in it).",
                parent=self.root)
            return
        self._register(relay)

    def _register(self, relay):
        """Add a relay that exists to the list, unless it's there already, and show it."""
        projects, _ = rp.load_projects(self.projects_path, self.env_path)
        project = rp.find_by_relay(projects, relay)
        if project:
            messagebox.showinfo("Add existing relay",
                                f"This relay is already in the list, as {project.name}.",
                                parent=self.root)
            self._switch_to(project.name)
            return
        folder = Path(relay)
        name = self._ask_project_name(
            folder.parent.name if folder.name == relay_create.RELAY_NAME else folder.name)
        if name:
            self._add_project(name, relay)

    def _add_project(self, name, relay, repo_dir=""):
        try:
            rp.add_project(self.projects_path, self.env_path, name, relay, repo_dir)
        except rp.RegistryError as exc:
            messagebox.showerror("Projects", f"{name} wasn't added to the list. {exc}",
                                 parent=self.root)
            return
        self._switch_to(name)

    def _ask_project_name(self, suggestion):
        """A valid new project name, or None if the question was cancelled."""
        projects, _ = rp.load_projects(self.projects_path, self.env_path)
        while True:
            name = simpledialog.askstring("Project name", "Name of this project:",
                                          initialvalue=suggestion, parent=self.root)
            if name is None:
                return None
            problem = rp.name_problem(name, projects)
            if problem is None:
                return name.strip()
            messagebox.showerror("Project name", problem, parent=self.root)
            suggestion = name

    # ------------------------------------------------------------ architect

    def _architect_running(self):
        return self._project is not None and self.launcher.architect_running(
            self._project.relay_dir, self._project.architect_session_id)

    def _update_architect_button(self):
        running = self._architect_running()
        has_repo = self._project is not None and os.path.isdir(self._project.repo_dir)
        self.architect_button.configure(text="Architect running" if running else "Architect")
        self._enable(self.architect_button, has_repo and not running)
        self.architect_tooltip.text = "" if has_repo or running else (
            "This project needs a repo_dir that exists, in projects.json")

    def _open_architect(self):
        """A click on Architect: set it up the first time, after that open its window."""
        self._load_projects()  # projects.json can have changed since the last check
        project = self._project
        self._update_architect_button()
        if self.architect_button.instate(["disabled"]):
            return
        if not project.architect_session_id:
            self._set_up_architect(project)
            return
        try:
            command = rl.architect_command(
                project.architect_session_id, project.architect_name, project.architect_mode,
                project.architect_prompt_file, project.architect_started)
            process = self.launcher.start_architect(
                project.relay_dir, project.architect_session_id, command, project.repo_dir)
        except ValueError as exc:
            self._show_message(f"The architect wasn't started: {exc}")
            return
        except OSError as exc:
            self._show_message(f"The architect couldn't be started: {exc}")
            return
        self.message.configure(text="")
        if not project.architect_started:
            try:
                rp.update_project(self.projects_path, project.name, {"architect_started": True})
            except rp.RegistryError as exc:
                self._show_message("The architect was started, but architect_started couldn't "
                                   f"be set to true. {exc}")
        self._update_architect_button()
        self._watch_architect(process, project.name)

    def _set_up_architect(self, project):
        def save(name, prompt_file, mode):
            if prompt_file:  # a relative path starts at projects.json, as when it's read
                prompt_file = os.path.normpath(self.projects_path.parent / prompt_file)
            session_id = str(uuid.uuid4())
            problem = rl.architect_problem(session_id, name, mode, prompt_file)
            if problem:
                return problem
            try:
                rp.update_project(self.projects_path, project.name, {
                    "architect_session_id": session_id, "architect_name": name,
                    "architect_prompt_file": prompt_file, "architect_mode": mode,
                    "architect_started": False})
            except rp.RegistryError as exc:
                return str(exc)
            self.message.configure(text="The architect is set up. Click Architect to open it.",
                                   foreground="")
            return None

        dialogs.ArchitectDialog(self.root, project, save).run()

    def _watch_architect(self, process, name):
        """Enable the button again as soon as the window is closed."""
        code = process.poll()
        if code is None:
            self.root.after(WATCH_MS, lambda: self._watch_architect(process, name))
            return
        self.check()
        if code not in (0, rl.WINDOW_CLOSED):
            self._show_message(
                f"The architect window of {name} ended with an error. If Claude said there's no "
                "such conversation, set architect_started to false in projects.json. If it said "
                "the ID is already in use, set it to true.")

    # ------------------------------------------------------------ creating

    def _new_relay(self):
        folder = filedialog.askdirectory(parent=self.root, mustexist=True,
                                         title="Choose the project folder for the new relay")
        if not folder:
            return
        project_dir = Path(os.path.normpath(folder))
        relay = project_dir / relay_create.RELAY_NAME
        if os.path.lexists(relay):
            self._offer_existing(relay)
            return
        try:
            rp.read_entries(self.projects_path)  # find out now, not after creating it
        except rp.RegistryError as exc:
            messagebox.showerror("New relay", f"Nothing was created. {exc}", parent=self.root)
            return
        name = self._ask_project_name(project_dir.name)
        if not name:
            return
        if not messagebox.askyesno(
                "New relay", f"Create a relay for {name}?\n\n{relay}\n\nIt will contain "
                f"{', '.join(relay_create.RULE_FILES)}.", parent=self.root):
            return
        try:
            relay_create.create_relay(project_dir, name)
        except OSError as exc:
            messagebox.showerror("New relay", f"The relay wasn't created: {exc}",
                                 parent=self.root)
            return
        note = self._offer_gitignore_line(project_dir)
        self._add_project(name, str(relay), str(project_dir))
        dialogs.show_line(self.root, "Relay created",
                          f"Created {relay}\n{note}\n\nTo start the architect, open a Claude "
                          "chat that can read this folder and give it this line:",
                          relay_create.architect_start_line(relay))

    def _offer_existing(self, relay):
        if not rp.is_relay(relay):
            messagebox.showerror(
                "New relay", f"{relay} already exists, but it isn't a relay: it has no "
                "ROUTING.md and no session folder. Nothing was changed.", parent=self.root)
        elif messagebox.askyesno(
                "New relay", f"This project already has a relay:\n\n{relay}\n\nIt won't be "
                "changed. Add it to the project list instead?", parent=self.root):
            self._register(str(relay))

    def _offer_gitignore_line(self, project_dir):
        """Ask before adding the relay line to .gitignore. Returns what happened."""
        line = relay_create.GITIGNORE_LINE
        try:
            state = relay_create.gitignore_state(project_dir)
            if state == "not git":
                return "The project folder isn't a git repository, so .gitignore was skipped."
            if state == "present":
                return f".gitignore already has the line {line}"
            if not messagebox.askyesno(
                    "New relay", f"Add this line to {project_dir / '.gitignore'}?\n\n{line}\n\n"
                    "Git then ignores the session message folders, but keeps tracking the "
                    "three rule files.", parent=self.root):
                return f".gitignore wasn't changed. The line to add yourself is {line}"
            relay_create.add_gitignore_line(project_dir)
            return f"Added {line} to .gitignore."
        except OSError as exc:
            return f".gitignore wasn't changed: {exc}"

    def _new_session(self):
        if relay_problem(self._project, self.env_path, self.projects_path):
            messagebox.showerror("New session", "There's no relay to add a session to. Choose a "
                                 "project, or add a relay first.", parent=self.root)
            return
        relay = self._project.relay_dir
        created = []

        def create(folder, session_name, work_folder):
            projects, _ = rp.load_projects(self.projects_path, self.env_path)
            problem = relay_create.session_problem(relay, folder, session_name, work_folder,
                                                   projects)
            if problem:
                return problem
            _, notes = rf.work_folders(projects)
            question = [f"Create {folder} in this relay?", os.path.join(relay, folder),
                        "It will contain to_architect, to_builder and STATE.md.",
                        f"Work folder: {work_folder}   (branch: {pf.branch(work_folder)})"]
            if not messagebox.askyesno("New session", "\n\n".join(question + notes),
                                       parent=dialog):
                return ""
            try:
                relay_create.create_session(relay, folder, session_name, work_folder,
                                            projects, self.started)
            except (OSError, ValueError) as exc:
                return f"The session wasn't created: {exc}"
            created.append(folder)
            return True

        dialog = dialogs.NewSessionDialog(self.root, self._project.repo_dir, create)
        dialog.run()
        if created:
            self.check_now()
            dialogs.show_line(self.root, "Session created",
                              f"Created {created[0]}.\n\nGive the architect this line for the "
                              "\"Who's who\" table in ROUTING.md. Replace the part in angle "
                              "brackets with what the session does.",
                              relay_create.whos_who_line(created[0]))

    # ------------------------------------------------------------ runs

    def _key(self, folder):
        """How the launcher knows a session: two projects can have the same folder name."""
        return os.path.join(self._relay_dir, folder)

    def _add_buttons(self, row):
        index = len(self._buttons)
        for buttons, col, text, command in (
                (self._buttons, START_COL, "Start", self._start),
                (self._log_buttons, LOG_COL, "Log", self._open_log),
                (self._stop_buttons, STOP_COL, "Stop", self._stop)):
            button = ttk.Button(self.cells, text=text, width=len(text) + 1,
                                command=lambda command=command: command(index))
            button.grid(row=row, column=col, padx=2)
            buttons.append(button)
        self._tooltips.append(Tooltip(self._buttons[index]))

    @staticmethod
    def _enable(button, enabled):
        button.state(["!disabled" if enabled else "disabled"])

    def _read_state(self, folder):
        return rl.read_state(os.path.join(self._relay_dir, folder, rl.STATE_FILE))

    def _check_folders(self):
        """Check the work folder of every session in the table, against all projects."""
        projects, _ = rp.load_projects(self.projects_path, self.env_path)
        uses, self._folder_notes = rf.work_folders(projects)
        self._folder_problems = {
            folder: rf.folder_problem(state["work_folder"], self._key(folder), uses)
            for folder, state in self._states.items() if state and state["work_folder"]}

    def _start_problem(self, session):
        state = self._states.get(session.name)
        running = self.launcher.is_running(self._key(session.name), state and state["session_name"])
        return rl.start_problem(session, state, self._folder_problems.get(session.name),
                                running, self._mode, self._auto_answer)

    def _start(self, index):
        """A click on a Start button: check again, then start one run."""
        folder = self._sessions[index].name
        relay_dir, key = self._relay_dir, self._key(folder)
        # The table can be as old as the check interval, so read this session again.
        session = rc.scan_session(relay_dir, folder)
        state = self._states[folder] = self._read_state(folder)
        self._check_folders()
        self._sessions[index] = session
        self._selected = folder
        self._mode = mode = relay_env.permission_mode(self.env_path)
        self._auto_answer = relay_env.auto_answer(self.env_path)
        problem = self._start_problem(session)
        if problem:
            self._fill_table(self._sessions)
            self._show_message(f"{folder} wasn't started: {problem}")
            return
        name, work_folder = state["session_name"], state["work_folder"]
        waiting = self._waiting(session)
        try:
            self.launcher.start(key, name, work_folder, mode, job=waiting and waiting[0],
                                auto_answer=self._auto_answer == "on",
                                started=self.started.is_started(name))
        except rl.LogError as exc:
            self._show_message(f"{folder} was started, but not added to launch_log.txt: {exc}")
        except FileNotFoundError:
            self._show_message(f"{folder} couldn't be started: PowerShell wasn't found. "
                                   "Is it on your PATH?")
        except OSError as exc:
            self._show_message(f"{folder} couldn't be started: {exc}")
        self._fill_table(self._sessions)
        run = self.launcher.run_for(key)
        if run and run.state == "Running":
            self._mark_started(folder, name)
            self._watch(run)

    def _mark_started(self, folder, session_id):
        try:
            self.started.mark_started(session_id)
        except OSError as exc:
            self._show_message(f"{folder} was started, but sessions_started.json couldn't be "
                               f"saved: {exc}")

    def _expired_id(self, folder):
        """The session's ID if its last run showed that it no longer exists, or None."""
        run = self.launcher.run_for(self._key(folder))
        state = self._states.get(folder)
        if run and run.expired and state and state["session_name"] == run.session_name:
            return run.session_name
        return None

    def _start_fresh(self):
        """A click on Start fresh: ask, then give the expired session a new ID."""
        # Keep hold of these: the table can change while the question is open.
        folder, old_id = self._expired, self._expired_id(self._expired)
        state_file = os.path.join(self._key(folder), rl.STATE_FILE)
        if not messagebox.askyesno(
                "Start fresh",
                f"Start {folder} fresh? Its old conversation no longer exists.\n\nThis puts a "
                f"new session ID in the session_name line of\n{state_file}\n\nNothing else in "
                "that file changes. The next Start then creates the new session, which knows "
                "only what's in its files.", parent=self.root):
            return
        try:
            relay_create.start_fresh(state_file, old_id, self.started)
        except (OSError, ValueError) as exc:
            self._show_message(f"{folder} wasn't changed: {exc}")
            return
        self.check()
        self.message.configure(text=f"{folder} has a new session ID. Click Start to create "
                               "the session.", foreground="")

    def _watch(self, run):
        """Check again as soon as a run ends, so its end time is right."""
        if run.state == "Running":
            self.root.after(WATCH_MS, lambda: self._watch(run))
        else:
            self.check()

    def _stop(self, index):
        """A click on a Stop button: ask, then end that row's run."""
        # Keep hold of this run: the table can change while the question is open.
        folder = self._sessions[index].name
        run = self.launcher.run_for(self._key(folder))
        if not messagebox.askyesno(
                "Stop session",
                f"Stop {folder}? It may be in the middle of a change. Its work so far is "
                "saved in the session, but an unfinished edit may be left half-done.",
                parent=self.root):
            return
        try:
            run.stop()
        except OSError as exc:
            self._show_message(f"{folder} couldn't be stopped: {exc}")
        self._fill_table(self._sessions)

    def _newest_log(self, folder):
        state = self._states.get(folder)
        return state and rl.newest_log(self.launcher.logs_dir, state["session_name"])

    def _open_log(self, index):
        path = self._newest_log(self._sessions[index].name)
        if path is None:  # deleted since the last check
            self._fill_table(self._sessions)
            return
        try:
            os.startfile(path)
        except OSError as exc:
            self._show_message(f"Couldn't open {path.name}: {exc}")

    def _show_message(self, text):
        self.message.configure(text=text, foreground=DOT_ERROR)

    # ------------------------------------------------------------ feedback

    def _blink(self):
        self.dot.itemconfigure(self.dot_id, fill=DOT_BLINK)
        self.root.after(400, lambda: self.dot.itemconfigure(self.dot_id, fill=DOT_IDLE))

    def _show_error(self, text):
        self.dot.itemconfigure(self.dot_id, fill=DOT_ERROR)
        self.message.configure(text=text, foreground=DOT_ERROR)

    # ------------------------------------------------------------ settings

    def _apply_interval(self):
        current = self.settings["interval_seconds"]
        try:
            wanted = rc.clamp_interval(int(self.interval_var.get().strip()))
        except ValueError:
            wanted = current
        self.interval_var.set(str(wanted))
        if wanted != current:
            self.settings["interval_seconds"] = wanted
            if not rc.save_settings(self.settings_path, self.settings):
                self.message.configure(text="Couldn't save settings.json",
                                       foreground=DOT_ERROR)
            self._schedule()

    def _apply_quiet_hours(self):
        current = self.settings["quiet_hours"]
        try:
            wanted = rc.clamp_quiet_hours(int(self.quiet_var.get().strip()))
        except ValueError:
            wanted = current
        self.quiet_var.set(str(wanted))
        if wanted != current:
            self.settings["quiet_hours"] = wanted
            if not rc.save_settings(self.settings_path, self.settings):
                self.message.configure(text="Couldn't save settings.json",
                                       foreground=DOT_ERROR)
            if self._sessions:  # redraw from the last scan; no new read
                self._fill_table(self._sessions)

    def _on_tk_error(self, exc_type, exc, tb):
        # pythonw has no console: show the error instead of losing it.
        self._show_error(f"Error: {exc_type.__name__}: {exc}")


def main():
    root = tk.Tk()
    RelayMonitor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
