# Relay Monitor

A small, read-only window that watches the relay folder:

`C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea\Test_Project\Antigravity_Phases\_relay\`

It shows one row per session (any subfolder with `to_architect\` or `to_builder\`, except `_to_delete`). For each of the two folders, it shows:

- the latest message's number
- when the message was received (the file's creation time)
- its status (`new`, `read`, `done`, or `?` if the header is missing or broken)
- how many messages in that folder are `new`

A row is highlighted when its `to_architect` folder has a `new` message. When a check finds a `new` stop report it hasn't announced before, the system bell rings. Each message rings the bell once. Messages that were already there when the monitor started are shown in the table but don't ring. The window never takes focus or comes to the front by itself.

The top bar has a dot that blinks on each check (red means the relay couldn't be read), the last check time, the check interval (5 to 600 seconds, default 30, saved in `settings.json` here), and a **Check now** button.

The last column, **quiet**, shows `quiet 4h` (in calm blue) when a session seems to have gone silent: its latest `to_builder` message has been picked up (status `read` or `done`; the file's modified time counts as the pickup time), no `to_architect` message has arrived since, and more than the set number of hours have passed. A session whose latest `to_builder` message is still `new`, or that has none, is never quiet. There's no sound for it. Set the hours in the **Quiet after** box in the top bar (1 to 24, default 3). It's saved in `settings.json` next to the interval.

It only reads message headers (up to the first blank line). It never writes to the relay, runs git, or touches any session.

## Start it

Double-click `relay_monitor.bat`, or run:

```
C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea\Test_Project\factory_tools\relay_monitor\relay_monitor.bat
```

It needs the system Python (3.12 or newer, with tkinter). There's nothing to install.

## Start it at login (optional)

1. Press `Win+R`, type `shell:startup`, and press Enter. The Startup folder opens.
2. In another Explorer window, right-click `relay_monitor.bat` and choose **Show more options > Create shortcut**.
3. Move the new shortcut into the Startup folder.

To stop it starting at login, delete the shortcut from the Startup folder.

## Tests

```
cd C:\Users\Squanch\Documents\jkw_antigrav_cli_workarea\Test_Project\factory_tools\relay_monitor
python -m unittest discover -s tests -v
```

The tests use temporary folders, never the real relay.
