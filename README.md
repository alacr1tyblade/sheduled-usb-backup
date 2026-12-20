# Scheduled USB Backup

A small Windows program that copies a selected folder to a selected USB drive once a week.

## Requirements

- Windows 10 or later
- Python 3.8 or later
- No third-party Python packages

The program uses only Python's standard library. `requirements.txt` is kept as a note for package managers; there is nothing to install with `pip`.

## First run

1. Open a terminal in this folder.
2. Run:

   ```powershell
   python backup.py
   ```

3. Enter the source folder and a destination folder on the USB drive when asked.
4. Keep the USB drive connected during setup so the program can put its marker file in the drive root.

The first backup starts right after setup. Later backups run once a week, counted from the last successful copy.

## How it works

- The program checks the marker file on available drive letters, so the USB drive can still be found if Windows changes its letter.
- When a backup is due but the drive is disconnected, the program waits and checks again.
- Files with matching names in the destination are overwritten. Files found only in the destination are kept; the program does not delete them or keep old versions.
- The program checks for invalid or nested source/destination paths before copying.
- Settings are stored in `%LOCALAPPDATA%\ScheduledUSBBackup\setup.json`. A marker file is stored in the root of the selected drive.
- On a normal manual launch, the program configures startup for the current Windows user. It tries Task Scheduler first and falls back to the user's Startup folder if Task Scheduler access is denied.

After a normal launch, the program starts a separate background process. You can close the terminal; the backup process will keep running. Its output is saved to `%LOCALAPPDATA%\ScheduledUSBBackup\backup.log`.

To ask the background process to stop, run `python backup.py --stop`. If autostart is configured, it will start again at the next Windows sign-in.

## Local files

The project-local `setup.json`, if one is created, contains machine-specific paths and a drive marker key. It is ignored by Git. Do not commit local settings or the `.venv` folder.
