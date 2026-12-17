# Refocus Timer for Windows

Refocus Timer is a compact, always-on-top countdown timer and stopwatch for Windows 10 and 11 that helps you refocus when your mind wanders. It is designed with ADHD in mind. The project began as a Python port of Dan Hersam’s [original SnapTimer 0.2 for Lazarus](https://github.com/jaden/SnapTimer).

## Run Refocus Timer

Extract the Windows release ZIP and open **RefocusTimer.exe** from File Explorer, or build the executable using the instructions below. The portable x86 executable bundles Python, Tk, icons, alarm sounds, and countdown music. It targets standard Windows desktop PCs with x86, x64, or ARM64 processors. Windows on ARM runs it through its built-in x86 emulation. Use a regular Windows desktop session with Explorer for the notification area features.

To run from source, install [Python for Windows](https://www.python.org/downloads/windows/) with Tcl/Tk. Python 3.15 is recommended. The app also runs from source on Python 3.11 and later. Double-click **RefocusTimer.pyw** or run:

    python -m refocus_timer

The source has no third-party runtime dependencies. Both launchers accept a duration in the configured units. Omit it to use the saved duration.

    .\dist\RefocusTimer.exe 20 --start
    python -m refocus_timer 0
    python -m refocus_timer 5 --ini .\break.ini

## Use the timer

- Enter 0 for a stopwatch or 1–5999 for a countdown. Use **Up** and **Down** to change the value by five. Set seconds mode in **⋯ → Options → Timer** to enter seconds.
- Click **⋯** beside the controls, or right-click the time, for every command: Start/Pause, Reset, Take a break, Note a thought, Time report, Options, Save settings, About, and Exit.
- Pick what you are working on from the task dropdown under the time, and type the first small step or any note in the field beside it. Its dropdown lists your earlier comments, newest first. A session runs from the first Start until Reset, Exit, or a Start after the countdown finished, through pauses and automatic restarts, and is added to **sessions.csv** with its start and end times, total time, time without pauses, number of pauses, task, comment, and the countdown duration you set, which the report compares with the time it took. The task and comment it is saved with are the ones selected when it ends. Sessions without a task (the dropdown shows **Select** in grey; choose its blank first entry to clear the task), or that ran for less than a minute without pauses, are not saved; change the minimum in **⋯ → Options → Tasks**. The last task is selected again the next time the app opens.
- Edit the tasks with **Edit task list…** in **⋯ → Options → Tasks**, which opens **tasks.csv**, one task per line. The dropdown picks up changes the next time it opens. Hide the task line in the same tab; while it is hidden no task is selected and nothing is recorded.
- If Windows shuts down or the app closes unexpectedly, the session is recorded the next time the app opens, ending when it was last saved, within 30 seconds. If **sessions.csv** is open in a program that locks it, such as Excel, the session is kept in **sessions-unsaved.csv** and added on the next successful write.
- Click the coffee cup icon right of Reset (or press **Ctrl+B**) to take a break. It ends and records the session being timed, and the clock counts up in light blue with no limit, with **BREAK** shown in the task dropdown. Start a task, click the cup again, or reset to finish the break. Breaks are recorded in **sessions.csv** with the task **BREAK**. The time at the left of the controls, as **00:50 since break**, shows how long you have been going since the end of your last break today, or since your first session today if you have not had one; it shows 00:00 before your first session of the day and during a break.
- Open **⋯ → Time report…** (or **Ctrl+D**) to see the time spent on each task on a day and over the seven days ending on it, with each task's share of **Total work** and breaks listed last. Breaks are shown but are not part of the total or the shares. The time counted is the time the timer ran, without pauses. The line under the date shows when the day's first session started and its last one ended, and how much of that time went to tasks. Use **◀** and **▶** or the **Left** and **Right** keys to change the day, and **Today** or **Home** to come back. A session that runs past midnight is split between the two days. Each task shows how many times it was paused, and **Estimates on this day** lists each countdown session with the duration you set, the time it took, and the difference. Under each total, **Estimates** shows how accurate your estimates were for the sessions that have one: 100% minus the average miss as a share of each estimate (a 10-minute task that took 20 counts as much as a 60-minute one that took 120), and the time taken as a share of the time expected, where above 100% means your estimates were too short. The report opens beside the timer and updates when a session is recorded. Options also opens beside the timer.
- Press **Enter** to start or pause. Click the time to start or pause and double-click to reset. **Ctrl+R** also resets. **Esc** closes the app.
- With **Show elapsed time** in **⋯ → Options → Timer**, the number right of the countdown, at the same size, counts how many times the countdown ran out and restarted automatically. Right of it, in a smaller font, the upper time counts from the first Start through pauses and automatic restarts, and the lower one counts the time since the timer was reset or the countdown finished. All three return to zero when the timer starts again. The restart count and elapsed time turn red after 3 automatic restarts; set 1 to 10 with **Red after … restarts** beside the option.
- A thin bar under the time shrinks as the countdown runs, so you can see the time left at a glance. Turn it off with **Show a bar under the time for the time left** in **⋯ → Options → Timer**.
- Press **Ctrl+N**, or choose **Note a thought…**, to write down a stray thought without leaving your task. Notes go to **inbox.csv** beside the session log, with the time and the current task. Open it with **Open notes** in **⋯ → Options → Tasks**.
- With **Use shortcuts from any program** in **⋯ → Options → Window**, on by default, **Ctrl+Alt+P** starts or pauses the timer and **Ctrl+Alt+N** opens the note box while you work in another program. A shortcut that another program already uses is left to that program.
- Enable **Restart the countdown after the alarm** in **⋯ → Options → Timer** and set **Each restart lasts** below it. Pick a decimal from **0.1** to **1**; the default **0.5** makes each restart half as long as the one before, and **1** repeats the full duration. Each shortened restart uses that share of the previous duration, rounded down to a whole second with a one-minute minimum. Reset returns to the starting duration.
- Use **⋯ → Options → Sound** to select message, Windows notification, WAV, and program/file alarms. Use **Test** beside each alarm to try it immediately. Windows controls where notification icons appear and can suppress notification pop-ups when Do Not Disturb is on.
- **Play music** is enabled by default in **⋯ → Options → Sound**. Use the **Music volume** slider beside it to keep the music quieter than other programs; you hear the change while you drag it, and alarms always play at full volume. With **Pause music while other programs play sound**, on by default, the music pauses once another program, such as a video in a browser, has played sound for about a second, and continues after five seconds of quiet. Short sounds such as notifications and Windows system sounds are ignored, and the alarms still play. Only the default playback device is checked. Refocus Timer plays the bundled tracks in numeric order. Each countdown gets one looping track, and the playlist wraps after the last track. Pause holds the track at its current position, and Reset returns to the first track. The WAV alarm plays once each time the countdown ends. An automatic restart with music waits for it to finish before starting the next countdown. When running from source, place any additional numbered MP3 or WAV files in `refocus_timer/assets/music`.
- Right-click the notification icon to see the time and controls. Click it to restore a window minimized to the notification area or to pause or resume a visible timer.
- Moving the pointer out of the timer window switches to compact mode and keeps the clock at the size you set by resizing the window. Move the pointer back over the clock to restore the controls. Use **Ctrl+M** to switch modes manually. Compact mode keeps the task line under the clock as a reminder of what you are doing; turn this off with **Keep it in compact mode** in **⋯ → Options → Tasks**.
- Keep the window on top, minimize it to the notification area, choose its startup position, and turn automatic saving on or off in **⋯ → Options → Window**.
- Resize the window to change the clock text size. Set the font family, style, and colors in **⋯ → Options → Appearance**.

Settings are saved automatically by default to **%LOCALAPPDATA%\RefocusTimer\refocus_timer.ini**. If you used this app under its earlier name, SnapTimer, it keeps using your existing **snaptimer.ini**. The first-run defaults keep the window on top, remember its position, show elapsed time, and restart the countdown after playing `alarm_03.wav`. The clock uses bold green Arial on a black background. For a portable setup, launch once with **--portable** from a writable folder. Subsequent launches use the INI beside the executable when it exists. You can also copy in an existing SnapTimer INI or use **--ini PATH** to give an instance its own settings. The task list and session log are stored beside the INI file, so **--portable** and **--ini** give each setup its own. Relative alarm paths are first resolved beside the INI, then beside the executable or source launcher, and then against the bundled assets.

## Project structure

| Module | Responsibility |
| --- | --- |
| timer.py | Countdown and stopwatch state. Fractional time survives pause and resume, and expiration fires once. |
| settings.py | Original INI keys, defaults, path resolution, and atomic writes. |
| soundtrack.py | Ticking, one looping music track per interval, and whether an automatic restart waits for the alarm. |
| tasks.py | Task list, session log CSV files, the session being timed, and recovery after a crash. |
| audio_sessions.py | Whether another program is playing sound, from the Windows per-app audio meters. |
| report.py | Time per task for a day and the seven days ending on it, and the report window. |
| app.py, options.py | Main timer window, task line, commands, window placement, and the tabbed options dialog. |
| windows.py, alerts.py, music.py | Win32 calls for the notification icon, global shortcuts, and window geometry, WAV and MCI playback, and opening configured files. |

The port fixes the original countdown’s off-by-one display, applies appearance changes without resetting an active timer, and restores the controls when exiting compact mode.

## Verify and build

Run the timer, settings, and sound sequencing tests from a PowerShell prompt at the project root. GitHub Actions runs them, and pyflakes, on every push and pull request.

    python -B -m unittest discover -s tests -v

On an interactive Windows desktop with an audio device and Explorer, enable the desktop integration checks before running the same suite:

    $env:REFOCUS_TIMER_GUI_TESTS = '1'
    python -B -m unittest discover -s tests -v

To reproduce the portable x86 build, run the following with a **32-bit** installation of Python with Tcl/Tk. Use an interpreter matching the desired architecture to build a native x64 or ARM64 version.

    python -m venv .build-env
    .\.build-env\Scripts\python.exe -m pip install -r requirements-build.txt
    .\.build-env\Scripts\python.exe build.py

The build writes **dist/RefocusTimer.exe** and includes numbered MP3 and WAV files present in `refocus_timer/assets/music`. To create **dist/RefocusTimer-Windows.zip** for distribution, make FFmpeg available on PATH and run:

    .\.build-env\Scripts\python.exe build.py --release

You can pass the path to FFmpeg after `--release`. The ZIP contains the executable, this README, and `MUSIC-CREDITS.md`. The release stores any MP3 tracks in WAV containers so Windows can play them through its waveform audio driver. The audio is copied without re-encoding.

## Attribution

The original [SnapTimer](https://github.com/jaden/SnapTimer) was written by Dan Hersam and described as freeware in the original readme. The bundled sounds and icons come from the supplied source. The original project credits [Freesound](https://freesound.org/), A1 Free Sound Effects, and FatCow's icon collection.

Countdown recording credits and licenses are listed in `MUSIC-CREDITS.md` in the Windows ZIP and in `refocus_timer/assets/music/ATTRIBUTION.md` in the source folder.

## Changelog

### 2026-12-17

- Listed breaks in the report without counting them in the total, which is now **Total work**, and added an estimate accuracy line under the day and 7-day totals.
- Replaced the Break button with a coffee cup icon right of Reset, centered the restart count between the clock and the elapsed time, showed BREAK in the task dropdown during a break, labeled the time since the last break as "since break" at the left of the controls, and removed Compact mode from the command menu (the pointer and Ctrl+M still switch it).

### 2026-12-15

- Paused the countdown music while another program plays sound, resuming after five seconds of quiet, with an option on the Sound tab to turn this off.
- Moved the restart count beside the countdown at the same size, followed by the elapsed time and the time since the timer stopped, which all reset when the timer starts again. A Start after a finished countdown now begins a new session.
- Removed the **Loop alarm audio** option. The alarm now plays once, so it no longer keeps playing through automatically restarted countdowns.
- Opened Options beside the timer, made the restart length a decimal from 0.1 to 1 (0.5 by default), and turned the count and elapsed time red after a set number of restarts (1 to 10) instead of minutes.
- Showed **Select** in grey when no task is chosen, put the time since the last break before the Break button, and opened the time report beside the timer.
- Added an option to keep the task line in compact mode, a time-remaining bar, the set duration compared with the time taken in the report, pause counts in the report, a note box for stray thoughts, and Ctrl+Alt+P and Ctrl+Alt+N shortcuts that work from any program.

### 2026-12-13

- Regrouped Options into Timer, Sound, Window, and Appearance tabs, moved the restart fraction from the main window into the Timer tab, and added a music volume slider that leaves alarms at full volume.
- Added a task dropdown and comment field under the time. Each session with a task is saved to sessions.csv when it is reset or the app exits, with total and unpaused time, pauses, and the comment. Earlier comments can be picked again, and a session interrupted by a crash is recovered at the next launch.
- Added a Break button that ends the current session and counts the break up until a task starts, records breaks as BREAK, and shows the time since the last break today beside the duration.
- Added a time report with each task's time and share for a chosen day and the seven days ending on it, the day's first start to last end, and buttons and arrow keys to move between days.

### 2026-12-12

- Fixed the saved window size growing by a pixel on monitors where Tk reports a fractional display scale.

### 2026-12-10

- Renamed the app from SnapTimer to Refocus Timer, including the executable, Python package, and settings file. Existing SnapTimer settings remain in use.

### 2026-12-08

- Made the window as compact as possible on every monitor. The title bar, fonts, and window size now follow each monitor's display scale, the menu bar is replaced by a **⋯** command button, and the maximize button is disabled.

### 2026-12-07

- Fixed resizing the window in compact mode being undone when the controls returned. The clock now keeps the size you set in either mode.
- Changed the default clock color to green.
- Added a red warning when the elapsed time passes a limit set in **Options → General**, 30 minutes by default.
- Added a count of automatic restarts beneath the elapsed time.
- Fixed the window content extending past the frame's right edge on a monitor with a different display scale. SnapTimer now declares per-monitor DPI awareness, so Windows no longer stretches the window.
- Moved sound and alarm sequencing into its own tested module, kept the Windows layer independent of timer state, and added CI checks. Behavior is unchanged.

### 2026-11-26

- Updated the first-run Options defaults, including bold red Arial on black, and bundled countdown music with credits in the Windows release.

### 2026-11-24

- Fixed compact mode shrinking the clock text after resizing the window.
- Published the Python port in a standalone GitHub repository with credit to Dan Hersam. The countdown music and locally built executable were kept out of the repository.

### 2026-11-23

- Added an optional elapsed-time clock beside the countdown in both window modes. It counts through pauses and automatic restarts, freezes on Stop/Reset, and starts at zero on the next fresh Start.
- Added optional countdown music from numbered MP3 or WAV files. One track loops per interval, playback resumes from the paused position, and automatic restarts wait for the WAV alarm before moving to the next track.
- Added preset and custom restart fractions to shorten each successive countdown, with a one-minute minimum. Reset restores the original duration.
- Made the clock text scale with the window in both modes and kept the title bar draggable and the minimize button accessible at small sizes.
- Moved the controls to the right and added automatic compact mode when the pointer leaves the window. Moving back over the clock restores the controls and previous window size.
- Reduced the default and minimum window sizes, tightened clock padding.

### 2026-11-20

- Completed the initial Python port for Windows 10 and 11, preserving the countdown, stopwatch, tray controls, alarms, and compatibility with existing SnapTimer INI settings.
