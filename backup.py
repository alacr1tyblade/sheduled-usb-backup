from pathlib import Path
from shutil import copytree, Error
from datetime import date, timedelta
import json
import os
import random
import string
import subprocess
import sys
import time


if os.name == 'nt':
    config_dir = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'ScheduledUSBBackup'
else:
    config_dir = Path.home() / '.scheduled-usb-backup'

setup_file = config_dir / 'setup.json'
old_setup_file = Path(__file__).resolve().parent / 'setup.json'
marker_file_name = 'marker_file.txt'
backup_interval = timedelta(weeks=1)
log_file = config_dir / 'backup.log'
stop_file = config_dir / 'stop.request'


def checks(src_path, dst_path):
    if not src_path.exists():
        print('please choose the correct source path')
        return False

    if not src_path.is_dir():
        print('source path is not a folder')
        return False

    if dst_path.exists() and not dst_path.is_dir():
        print('destination path is not a folder')
        return False

    src_path = src_path.resolve()
    dst_path = dst_path.resolve()

    if src_path == dst_path:
        print('source and destination are the same folder')
        return False

    try:
        dst_path.relative_to(src_path)
        print('destination is inside source')
        return False
    except ValueError:
        pass

    try:
        src_path.relative_to(dst_path)
        print('source is inside destination')
        return False
    except ValueError:
        pass

    return True


def copy_backup(src_path, dst_path):
    if not checks(src_path, dst_path):
        return False

    try:
        copytree(src_path, dst_path, dirs_exist_ok=True)
    except (OSError, Error) as e:
        print(f'copy failed: {e}')
        return False

    print('backup completed')
    return True


def save_setup(data):
    config_dir.mkdir(parents=True, exist_ok=True)
    temp_setup_file = setup_file.with_suffix('.tmp')
    temp_setup_file.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding='utf-8'
    )
    temp_setup_file.replace(setup_file)


def load_setup():
    if setup_file.exists():
        setup_to_read = setup_file
    elif old_setup_file.exists():
        setup_to_read = old_setup_file
    else:
        raise FileNotFoundError('setup.json was not found')

    data = json.loads(setup_to_read.read_text(encoding='utf-8'))
    for name in ('key', 'source_path', 'destination_path', 'date'):
        if name not in data:
            raise ValueError(f'{name} is missing from setup.json')

    setup_changed = setup_to_read != setup_file
    if 'destination_relative_path' not in data:
        old_dst_path = Path(data['destination_path']).resolve()
        drive_root = Path(old_dst_path.anchor)
        data['destination_relative_path'] = str(old_dst_path.relative_to(drive_root))
        setup_changed = True

    if 'backup_done' not in data:
        data['backup_done'] = False
        setup_changed = True

    relative_dst_path = Path(data['destination_relative_path'])
    if relative_dst_path.is_absolute() or relative_dst_path.drive or '..' in relative_dst_path.parts:
        raise ValueError('destination path must stay inside the marked drive')

    if setup_changed:
        save_setup(data)

    return data


def create_marker_file(dst_path):
    drive_root = Path(dst_path.resolve().anchor)
    if not drive_root.is_dir():
        raise FileNotFoundError(f'drive is not available: {drive_root}')

    marker_file_path = drive_root / marker_file_name
    key = ''
    for i in range(50):
        key += str(random.randint(0, 9))

    with marker_file_path.open('x', encoding='utf-8') as f:
        f.write(key)
    return key


def setup_function(src_path, dst_path):
    if not checks(src_path, dst_path):
        return False

    drive_root = Path(dst_path.resolve().anchor)
    if not drive_root.is_dir():
        print(f'drive is not available: {drive_root}')
        return False

    try:
        relative_dst_path = dst_path.resolve().relative_to(drive_root.resolve())
        key = create_marker_file(dst_path)
        data = {
            'key': key,
            'source_path': str(src_path.resolve()),
            'destination_path': str(dst_path.resolve()),
            'destination_relative_path': str(relative_dst_path),
            'date': date.today().isoformat(),
            'backup_done': False
        }
        save_setup(data)
    except (OSError, ValueError) as e:
        print(f'setup failed: {e}')
        return False

    print(f'settings saved to {setup_file}')
    return True


def find_drive_by_marker(key, drive_roots=None):
    if drive_roots is None:
        drive_roots = [Path(f'{letter}:\\') for letter in string.ascii_uppercase]

    matching_drives = []
    for drive_root in drive_roots:
        marker_file_path = drive_root / marker_file_name
        try:
            marker_key = marker_file_path.read_text(encoding='utf-8').strip()
            if marker_key == key:
                matching_drives.append(drive_root)
        except (OSError, UnicodeError):
            pass

    if len(matching_drives) == 1:
        return matching_drives[0]
    if len(matching_drives) > 1:
        print('more than one drive has this marker, not choosing one')
    else:
        print('backup drive is not connected')
    return None


def schedule(data):
    if not data.get('backup_done', False):
        return True

    last_backup_date = date.fromisoformat(data['date'])
    return date.today() >= last_backup_date + backup_interval


def run_schedule(data):
    if os.name == 'nt':
        try:
            config_dir.mkdir(parents=True, exist_ok=True)
            lock_file = (config_dir / 'running.lock').open('a+')
            lock_file.seek(0, 2)
            if lock_file.tell() == 0:
                lock_file.write('0')
                lock_file.flush()
            lock_file.seek(0)
            import msvcrt
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            if 'lock_file' in locals():
                lock_file.close()
            print(f'could not start, another process may be running: {e}')
            return

    src_path = Path(data['source_path'])
    relative_dst_path = Path(data['destination_relative_path'])
    print('weekly backup process is running')

    while True:
        if stop_file.exists():
            stop_file.unlink()
            print('backup process stopped')
            return

        try:
            if not schedule(data):
                if not wait_for_stop(900):
                    return
                continue
        except (KeyError, ValueError) as e:
            print(f'schedule settings are broken: {e}')
            return

        drive_root = find_drive_by_marker(data['key'])
        if drive_root is None:
            if not wait_for_stop(60):
                return
            continue

        dst_path = drive_root / relative_dst_path
        if not copy_backup(src_path, dst_path):
            if not wait_for_stop(60):
                return
            continue

        updated_data = dict(data)
        updated_data['date'] = date.today().isoformat()
        updated_data['backup_done'] = True
        try:
            save_setup(updated_data)
        except OSError as e:
            print(f'backup completed, but date was not saved: {e}')
            if not wait_for_stop(60):
                return
            continue

        data = updated_data
        print(f'next backup is due after {data["date"]}')
        if not wait_for_stop(900):
            return


def wait_for_stop(seconds):
    waited = 0
    while waited < seconds:
        if stop_file.exists():
            stop_file.unlink()
            print('backup process stopped')
            return False
        sleep_time = min(5, seconds - waited)
        time.sleep(sleep_time)
        waited += sleep_time
    return True


def start_background():
    if os.name != 'nt':
        return False

    if getattr(sys, 'frozen', False):
        command = [sys.executable, '--background']
    else:
        command = [
            sys.executable,
            '-u',
            str(Path(__file__).resolve()),
            '--background'
        ]

    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        if stop_file.exists():
            stop_file.unlink()

        old_log_file = log_file.with_suffix('.log.old')
        if log_file.exists() and log_file.stat().st_size > 1_000_000:
            if old_log_file.exists():
                old_log_file.unlink()
            log_file.replace(old_log_file)

        with log_file.open('a', encoding='utf-8') as f:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.DETACHED_PROCESS
            )
    except OSError as e:
        print(f'could not start in background: {e}')
        return False

    print(f'backup is running in the background; log file: {log_file}')
    return True


def install_autostart():
    if os.name != 'nt':
        print('automatic startup only works on Windows')
        return False

    if getattr(sys, 'frozen', False):
        task_command = f'"{sys.executable}" --run'
    else:
        task_command = f'"{sys.executable}" "{Path(__file__).resolve()}" --run'

    try:
        result = subprocess.run(
            [
                'schtasks.exe', '/Create', '/SC', 'ONLOGON',
                '/TN', 'ScheduledUSBBackup', '/TR', task_command, '/F'
            ],
            capture_output=True,
            text=True,
            check=False
        )
        if result.returncode == 0:
            print('windows autostart is ready')
            return True
        error_message = result.stderr.strip() or result.stdout.strip()
    except OSError as e:
        error_message = str(e)

    startup_folder = (
        Path(os.environ['APPDATA']) /
        'Microsoft/Windows/Start Menu/Programs/Startup'
    )
    startup_file = startup_folder / 'ScheduledUSBBackup.cmd'
    try:
        startup_folder.mkdir(parents=True, exist_ok=True)
        startup_file.write_text(
            f'@echo off\r\nstart "" /min {task_command}\r\n',
            encoding='utf-8'
        )
    except OSError as e:
        print(f'could not set autostart: {error_message}; {e}')
        return False

    print(f'task scheduler did not work, startup file was created: {startup_file}')
    return True


def main():
    run_from_autostart = '--run' in sys.argv
    run_in_background = '--background' in sys.argv

    if '--stop' in sys.argv:
        config_dir.mkdir(parents=True, exist_ok=True)
        stop_file.touch()
        print('stop requested; the backup process will close shortly')
        return

    try:
        if not setup_file.exists() and not old_setup_file.exists():
            if run_from_autostart or run_in_background:
                print('settings are missing, run the program manually first')
                return

            src_path = Path(input('folder to back up: ').strip().strip('"'))
            dst_path = Path(input('folder on the usb drive for backups: ').strip().strip('"'))
            if not setup_function(src_path, dst_path):
                return

        data = load_setup()
    except (OSError, ValueError, KeyError) as e:
        print(f'could not load settings: {e}')
        return

    if run_in_background:
        run_schedule(data)
        return

    if not run_from_autostart:
        install_autostart()

    if not start_background():
        run_schedule(data)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nbackup process stopped')
