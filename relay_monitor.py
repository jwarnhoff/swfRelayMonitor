"""Relay Monitor: a small read-only window over the relay folder.

Shows, for each session, the latest message in each direction, its status,
and how many messages are 'new'. Pops up (once per message) when a new stop
report lands in a to_architect folder. It never writes to the relay.

Start with relay_monitor.bat (pythonw, no console).
"""

import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import relay_core as rc

RELAY_DIR = Path(r"C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea"
                 r"\Test_Project\Antigravity_Phases\_relay")
SETTINGS_PATH = Path(__file__).resolve().parent / "settings.json"

DOT_IDLE = "#9aa0a6"
DOT_BLINK = "#1e9e48"
DOT_ERROR = "#d93025"
HIGHLIGHT = "#ffe08a"

COLUMNS = (
    ("session", "Session", 170, "w"),
    ("a_num", "to_architect", 85, "center"),
    ("a_recv", "received", 95, "center"),
    ("a_status", "status", 55, "center"),
    ("a_new", "new", 40, "center"),
    ("b_num", "to_builder", 85, "center"),
    ("b_recv", "received", 95, "center"),
    ("b_status", "status", 55, "center"),
    ("b_new", "new", 40, "center"),
)


def fmt_received(created):
    if created is None:
        return "?"
    return time.strftime("%d %b %H:%M", time.localtime(created))


def folder_cells(info):
    if info is None:  # session has no such folder
        return ("—", "", "", "")
    if info.latest_number is None:  # folder is empty
        return ("—", "", "", str(info.new_count))
    return ("#" + info.latest_number, fmt_received(info.latest_created),
            info.latest_status, str(info.new_count))


class RelayMonitor:
    def __init__(self, root, relay_dir=RELAY_DIR, settings_path=SETTINGS_PATH):
        self.root = root
        self.relay_dir = Path(relay_dir)
        self.settings_path = Path(settings_path)
        self.settings = rc.load_settings(self.settings_path)
        self.announcer = rc.Announcer()
        self._after_id = None
        self._popups = []

        root.title("Relay Monitor")
        root.geometry("780x190")
        root.minsize(380, 130)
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

        ttk.Button(bar, text="Check now", command=self.check_now).grid(row=0, column=6)

        table = ttk.Frame(root)
        table.grid(row=1, column=0, sticky="nsew", padx=6)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(table, columns=[c[0] for c in COLUMNS],
                                 show="headings", height=4, selectmode="none")
        for key, heading, width, anchor in COLUMNS:
            self.tree.heading(key, text=heading, anchor=anchor)
            self.tree.column(key, width=width, minwidth=30, anchor=anchor,
                             stretch=(key == "session"))
        self.tree.tag_configure("arch_new", background=HIGHLIGHT)

        vsb = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        self.message = ttk.Label(root, text="", foreground=DOT_ERROR, padding=(6, 2))
        self.message.grid(row=2, column=0, sticky="ew")

    # ------------------------------------------------------------ checking

    def check(self):
        """One read-only pass over the relay. Never raises."""
        now = time.strftime("%H:%M:%S")
        self.last_check.configure(text=f"Last check: {now}")
        try:
            sessions = rc.scan_relay(self.relay_dir)
        except OSError as exc:
            self._show_error(f"Can't read relay folder: {exc.strerror or exc}")
            return
        except Exception as exc:  # never crash the window
            self._show_error(f"Check failed: {exc}")
            return

        self.message.configure(text="")
        self._blink()
        self._fill_table(sessions)
        fresh = self.announcer.check(sessions)
        if fresh:
            self._popup(fresh)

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
        names = [s.name for s in sessions]
        for iid in self.tree.get_children():
            if iid not in names:
                self.tree.delete(iid)
        for index, session in enumerate(sessions):
            arch = session.folders["to_architect"]
            values = ((session.name,) + folder_cells(arch)
                      + folder_cells(session.folders["to_builder"]))
            tags = ("arch_new",) if arch is not None and arch.new_count else ()
            if self.tree.exists(session.name):
                self.tree.item(session.name, values=values, tags=tags)
                self.tree.move(session.name, "", index)
            else:
                self.tree.insert("", index, iid=session.name, values=values, tags=tags)
        if not sessions:
            self.message.configure(text="No sessions found in the relay folder.",
                                   foreground="")

    # ------------------------------------------------------------ feedback

    def _blink(self):
        self.dot.itemconfigure(self.dot_id, fill=DOT_BLINK)
        self.root.after(400, lambda: self.dot.itemconfigure(self.dot_id, fill=DOT_IDLE))

    def _show_error(self, text):
        self.dot.itemconfigure(self.dot_id, fill=DOT_ERROR)
        self.message.configure(text=text, foreground=DOT_ERROR)

    def _popup(self, fresh):
        """Small always-on-top popup plus the system bell. The only focus grab."""
        lines = []
        for session, number, created in fresh:
            hhmm = time.strftime("%H:%M", time.localtime(created if created else time.time()))
            lines.append(f"New stop report: {session} #{number}, {hhmm}")

        win = tk.Toplevel(self.root)
        win.title("Relay Monitor")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        ttk.Label(win, text="\n".join(lines), justify="left",
                  padding=(16, 12, 16, 8)).pack()
        ttk.Button(win, text="OK", command=win.destroy).pack(pady=(0, 10))
        win.bind("<Return>", lambda e: win.destroy())
        win.bind("<Escape>", lambda e: win.destroy())

        self._popups = [p for p in self._popups if p.winfo_exists()]
        offset = 40 * len(self._popups)
        self._popups.append(win)
        win.update_idletasks()
        x = win.winfo_screenwidth() - win.winfo_reqwidth() - 30
        y = win.winfo_screenheight() - win.winfo_reqheight() - 90 - offset
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.lift()
        win.focus_force()
        self.root.bell()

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

    def _on_tk_error(self, exc_type, exc, tb):
        # pythonw has no console: show the error instead of losing it.
        self._show_error(f"Error: {exc_type.__name__}: {exc}")


def main():
    root = tk.Tk()
    RelayMonitor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
