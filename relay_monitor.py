"""Relay Monitor: a small read-only window over the relay folder.

Shows, for each session, the latest message in each direction, its status,
how many messages are 'new', and a calm "quiet Nh" marker when a builder
picked up its message but hasn't reported back for a while. Rings the
system bell (once per message) when a new stop report lands in a
to_architect folder. A Start button per session opens its builder in a
window for one round of work, after a click and a confirmation; the row shows
how the run is going. The window never takes focus and never writes to the relay.

Start with relay_monitor.bat (pythonw, no console).
"""

import os
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import relay_core as rc
import relay_env
import relay_launch as rl

# The tool's own files are next to this script, wherever it's started from.
TOOL_DIR = Path(__file__).resolve().parent
ENV_PATH = TOOL_DIR / ".env"
SETTINGS_PATH = TOOL_DIR / "settings.json"
LAUNCH_LOG_PATH = TOOL_DIR / "launch_log.txt"
LOGS_DIR = TOOL_DIR / "logs"  # one file per run

DOT_IDLE = "#9aa0a6"
DOT_BLINK = "#1e9e48"
DOT_ERROR = "#d93025"
HIGHLIGHT = "#ffe08a"
QUIET_BG = "#d6e4f2"  # calm blue for the quiet marker, unlike the amber highlight
QUIET_FG = "#2f5478"
TOOLTIP_BG = "#ffffe1"
RUN_FG = "#202124"
RUN_FAILED_FG = DOT_ERROR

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
GROUP_GAP = 3  # white gap before each group, so the groups read as blocks


def fmt_received(created):
    if created is None:
        return "?"
    return time.strftime("%d %b %H:%M", time.localtime(created))


def relay_dir_problem(relay_dir, env_path):
    """What's wrong with the RELAY_DIR setting and how to fix it, or None."""
    if not relay_dir:
        problem = "The relay folder isn't set."
    elif not os.path.isdir(relay_dir):
        problem = f"The relay folder doesn't exist: {relay_dir}"
    else:
        return None
    return (f"{problem}\nCopy .env.example to .env (if you haven't yet) and set "
            f"RELAY_DIR in it. Both are in {env_path.parent}")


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
                 launcher=None):
        self.root = root
        self.env_path = Path(env_path)
        self.settings_path = Path(settings_path)
        self.settings = rc.load_settings(self.settings_path)
        self.announcer = rc.Announcer()
        self._after_id = None
        self.launcher = launcher or rl.Launcher(LAUNCH_LOG_PATH, LOGS_DIR)
        self._relay_dir = ""
        self._sessions = []  # last scan, so a new quiet setting shows at once
        self._mode = ""  # permission mode for runs, from the last check
        self._states = {}  # session folder name -> STATE.md fields, from the last scan

        root.title("Relay Monitor")
        root.geometry("1090x190")
        root.minsize(470, 130)
        root.report_callback_exception = self._on_tk_error
        self._build()

        self.check()
        self._schedule()

    # ------------------------------------------------------------ layout

    def _build(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        bar = ttk.Frame(root, padding=(6, 4))
        bar.grid(row=0, column=0, sticky="ew")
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
        table.grid(row=1, column=0, sticky="nsew", padx=6)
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

        self.message = ttk.Label(root, text="", foreground=DOT_ERROR, padding=(6, 2))
        self.message.grid(row=2, column=0, sticky="ew")
        self.message.bind("<Configure>", lambda e: self.message.configure(
            wraplength=max(100, e.width - 12)))

    def _cell(self, row, col, text, bg, font=None, anchor="center", rowspan=1, columnspan=1):
        label = tk.Label(self.cells, text=text, bg=bg, anchor=anchor, padx=6, pady=2)
        if font:
            label.configure(font=font)
        gap = GROUP_GAP if (col - 1) % len(SUBCOLUMNS) == 0 and col > 0 else 0
        label.grid(row=row, column=col, rowspan=rowspan, columnspan=columnspan,
                   sticky="nsew", padx=(gap, 0))
        return label

    @staticmethod
    def _cell_bg(col, arch_new, quiet):
        """Session and to_architect cells turn amber when there's a new stop report.

        The quiet cell turns calm blue when the session has gone quiet.
        """
        if col == 0:
            return HIGHLIGHT if arch_new else TABLE_BG
        if col <= len(SUBCOLUMNS):
            return HIGHLIGHT if arch_new else ARCH_BG
        if col == QUIET_COL:
            return QUIET_BG if quiet is not None else TABLE_BG
        if col == RUN_COL:
            return TABLE_BG
        return BLDR_BG

    # ------------------------------------------------------------ checking

    def check(self):
        """One read-only pass over the relay. Never raises."""
        now = time.strftime("%H:%M:%S")
        self.last_check.configure(text=f"Last check: {now}")
        # Read every time, so setting RELAY_DIR takes effect without a restart.
        relay_dir = relay_env.relay_dir(self.env_path)
        problem = relay_dir_problem(relay_dir, self.env_path)
        if problem:
            self._show_error(problem)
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
        self._relay_dir = relay_dir
        self._mode = relay_env.permission_mode(self.env_path)
        self._sessions = sessions
        self._states = {session.name: self._read_state(session.name) for session in sessions}
        self._fill_table(sessions)
        if self.announcer.check(sessions):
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
            self._add_buttons(row)
        for i, (labels, session) in enumerate(zip(self._rows, sessions)):
            run = self.launcher.run_for(session.name)
            run_state = run.state if run else None
            problem = self._start_problem(session)
            self._enable(self._buttons[i], not problem)
            self._tooltips[i].text = problem or ""
            self._enable(self._log_buttons[i], self._newest_log(session.name) is not None)
            self._enable(self._stop_buttons[i], run_state == "running")
            arch = session.folders["to_architect"]
            arch_new = arch is not None and arch.new_count > 0
            quiet = rc.quiet_hours(session, self.settings["quiet_hours"], now)
            values = ((session.name,) + folder_cells(arch)
                      + folder_cells(session.folders["to_builder"])
                      + ("" if quiet is None else f"quiet {quiet}h",
                         run.text() if run else ""))
            for col, (label, value) in enumerate(zip(labels, values)):
                label.configure(text=value, bg=self._cell_bg(col, arch_new, quiet))
                if col == QUIET_COL:
                    label.configure(fg=QUIET_FG)
                elif col == RUN_COL:
                    label.configure(fg=RUN_FAILED_FG if run_state == "failed" else RUN_FG)
        if not sessions:
            self.message.configure(text="No sessions found in the relay folder.",
                                   foreground="")

    # ------------------------------------------------------------ runs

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

    def _start_problem(self, session):
        state = self._states.get(session.name)
        running = self.launcher.is_running(session.name, state and state["session_name"])
        return rl.start_problem(session, state, running, self._mode)

    def _start(self, index):
        """A click on a Start button: check again, ask, then start one run."""
        folder = self._sessions[index].name
        # The table can be as old as the check interval, so read this session again.
        session = rc.scan_session(self._relay_dir, folder)
        state = self._states[folder] = self._read_state(folder)
        self._sessions[index] = session
        self._mode = mode = relay_env.permission_mode(self.env_path)
        problem = self._start_problem(session)
        if problem:
            self._fill_table(self._sessions)
            self._show_run_error(f"{folder} wasn't started: {problem}")
            return
        name, work_folder = state["session_name"], state["work_folder"]
        if not messagebox.askyesno(
                "Start session",
                f"Run {folder} in {work_folder}? It opens in its own window, where you can "
                "watch and answer its questions, and closes when the work is finished "
                f"(mode: {mode}). Make sure this session isn't open anywhere else "
                "(Antigravity or a terminal).", parent=self.root):
            return
        try:
            self.launcher.start(folder, name, work_folder, mode)
        except rl.LogError as exc:
            self._show_run_error(f"{folder} was started, but not added to launch_log.txt: {exc}")
        except FileNotFoundError:
            self._show_run_error(f"{folder} couldn't be started: PowerShell wasn't found. "
                                   "Is it on your PATH?")
        except OSError as exc:
            self._show_run_error(f"{folder} couldn't be started: {exc}")
        self._fill_table(self._sessions)
        run = self.launcher.run_for(folder)
        if run and run.state == "running":
            self._watch(run)

    def _watch(self, run):
        """Check again as soon as a run ends, so its end time is right."""
        if run.state == "running":
            self.root.after(WATCH_MS, lambda: self._watch(run))
        else:
            self.check()

    def _stop(self, index):
        """A click on a Stop button: ask, then end that row's run."""
        # Keep hold of this run: the table can change while the question is open.
        folder = self._sessions[index].name
        run = self.launcher.run_for(folder)
        if not messagebox.askyesno(
                "Stop session",
                f"Stop {folder}? It may be in the middle of a change. Its work so far is "
                "saved in the session, but an unfinished edit may be left half-done.",
                parent=self.root):
            return
        try:
            run.stop()
        except OSError as exc:
            self._show_run_error(f"{folder} couldn't be stopped: {exc}")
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
            self._show_run_error(f"Couldn't open {path.name}: {exc}")

    def _show_run_error(self, text):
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
