# Scheduled USB Backup

A small Windows program that copies a selected folder to a selected USB drive once a week.

## Download and use

Download `ScheduledUSBBackup.exe` from the latest GitHub Release and run it. Python does not need to be installed.

On the first run, enter the folder to back up and a destination folder on the USB drive. Keep the drive connected during setup so the program can put its marker file in the drive root. The first backup starts right after setup.

The program starts a background process and configures startup for the current Windows user. It tries Task Scheduler first and falls back to the user's Startup folder if Task Scheduler access is denied. After the background-start message appears, the console can be closed.

Later backups run once a week, counted from the last successful copy. If the drive is disconnected when a backup is due, the program waits and checks again.

## Backup behavior

- The program checks the marker file on available drive letters, so the USB drive can still be found if Windows changes its letter.
- Files with matching names in the destination are overwritten.
- Files found only in the destination are kept. The program does not delete them or keep old versions.
- The program checks for invalid or nested source/destination paths before copying.

Settings and logs are stored in `%LOCALAPPDATA%\ScheduledUSBBackup`.

To stop the background process, open PowerShell and run the downloaded executable with `--stop`, for example:

```powershell
.\ScheduledUSBBackup.exe --stop
```

## Build from source

The application itself uses only the Python standard library. PyInstaller is only needed to build the Windows executable:

```powershell
python -m pip install -r requirements-build.txt
python -m PyInstaller --clean --noconfirm --onefile --console --name ScheduledUSBBackup backup.py
```

The executable is created at `dist/ScheduledUSBBackup.exe`. Pushing a version tag such as `v0.1.0` triggers the GitHub Actions workflow to build the Windows executable and attach it to a release. You can also run **Build and release** manually from the Actions tab and enter an existing version tag.
