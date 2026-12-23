from pathlib import Path
from shutil import copytree, Error
from datetime import date, datetime, timedelta
import json
import locale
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


def append_log(message):
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().isoformat(timespec='seconds')
        with log_file.open('a', encoding='utf-8') as f:
            f.write(f'[{timestamp}] {message}\n')
    except (OSError, UnicodeError):
        pass


def checks(src_path, dst_path):
    if not isinstance(src_path, Path) or not isinstance(dst_path, Path):
        print('source and destination must be folder paths')
        return False

    try:
        src_exists = src_path.exists()
    except (OSError, ValueError) as e:
        print(f'could not access source path: {e}')
        return False

    if not src_exists:
        print('please choose the correct source path')
        return False

    try:
        if not src_path.is_dir():
            print('source is not a folder')
            return False
        if dst_path.exists() and not dst_path.is_dir():
            print('destination path is not a folder')
            return False
        src_path = src_path.resolve()
        dst_path = dst_path.resolve()
    except (OSError, ValueError) as e:
        print(f'could not resolve folder paths: {e}')
        return False

    if not src_path.is_dir():
        print('source path is not a folder')
        return False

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
        message = f'copy failed: {e}'
        append_log(message)
        print(message)
        return False

    message = 'backup completed'
    append_log(message)
    print(message)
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
    if not isinstance(data, dict):
        raise ValueError('setup.json must contain a JSON object')

    for name in ('key', 'source_path', 'destination_path', 'date'):
        if name not in data:
            raise ValueError(f'{name} is missing from setup.json')

    if not isinstance(data['key'], str) or len(data['key']) != 50 or not data['key'].isdigit():
        raise ValueError('key in setup.json is invalid')
    if not isinstance(data['source_path'], str) or not data['source_path']:
        raise ValueError('source_path in setup.json is invalid')
    if not isinstance(data['destination_path'], str) or not data['destination_path']:
        raise ValueError('destination_path in setup.json is invalid')
    if not isinstance(data['date'], str):
        raise ValueError('date in setup.json is invalid')
    date.fromisoformat(data['date'])

    setup_changed = setup_to_read != setup_file
    if 'destination_relative_path' not in data:
        old_dst_path = Path(data['destination_path']).resolve()
        drive_root = Path(old_dst_path.anchor)
        data['destination_relative_path'] = str(old_dst_path.relative_to(drive_root))
        setup_changed = True

    if 'backup_done' not in data:
        data['backup_done'] = False
        setup_changed = True
    if not isinstance(data['backup_done'], bool):
        raise ValueError('backup_done in setup.json must be true or false')

    if not isinstance(data['destination_relative_path'], str):
        raise ValueError('destination_relative_path in setup.json is invalid')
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
    try:
        existing_key = marker_file_path.read_text(encoding='utf-8').strip()
        if len(existing_key) == 50 and existing_key.isdigit():
            return existing_key
    except (OSError, UnicodeError):
        pass

    key = ''
    for i in range(50):
        key += str(random.randint(0, 9))

    marker_file_path.write_text(key, encoding='utf-8')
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
        message = f'setup failed: {e}'
        append_log(message)
        print(message)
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
        message = 'more than one drive has this marker, not choosing one'
        append_log(message)
        print(message)
    else:
        message = 'backup drive is not connected'
        append_log(message)
        print(message)
    return None


def schedule(data):
    if not data.get('backup_done', False):
        return True

    last_backup_date = date.fromisoformat(data['date'])
    return date.today() >= last_backup_date + backup_interval


def run_schedule(data):
    append_log('scheduled backup process running')
    lock_file = None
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
            if lock_file is not None:
                lock_file.close()
            print(f'could not start, another process may be running: {e}')
            append_log(f'could not acquire process lock: {e}')
            return

    src_path = Path(data['source_path'])
    relative_dst_path = Path(data['destination_relative_path'])
    print('weekly backup process is running')

    while True:
        if stop_file.exists():
            try:
                stop_file.unlink()
                message = 'backup process stopped'
                append_log(message)
                print(message)
            except OSError as e:
                append_log(f'could not remove stop request: {e}')
                print(f'could not remove stop request: {e}')
            return

        try:
            if not schedule(data):
                if not wait_for_stop(900):
                    return
                continue
        except (KeyError, ValueError) as e:
            message = f'schedule settings are broken: {e}'
            append_log(message)
            print(message)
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
            message = f'backup completed, but date was not saved: {e}'
            append_log(message)
            print(message)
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
            try:
                stop_file.unlink()
                message = 'backup process stopped'
                append_log(message)
                print(message)
            except OSError as e:
                append_log(f'could not remove stop request: {e}')
                print(f'could not remove stop request: {e}')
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
    except (OSError, subprocess.SubprocessError) as e:
        message = f'could not start in background: {e}'
        append_log(message)
        print(message)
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

    def decode_output(output):
        if not output:
            return ''
        if isinstance(output, str):
            return output

        encodings = [
            'utf-8-sig',
            locale.getpreferredencoding(False),
            'cp866',
            'cp1251',
        ]
        for encoding in encodings:
            if not encoding:
                continue
            try:
                return output.decode(encoding)
            except (LookupError, UnicodeDecodeError):
                pass
        return output.decode('utf-8', errors='replace')

    try:
        result = subprocess.run(
            [
                'schtasks.exe', '/Create', '/SC', 'ONLOGON',
                '/TN', 'ScheduledUSBBackup', '/TR', task_command, '/F'
            ],
            capture_output=True,
            check=False,
            timeout=30
        )
        if result.returncode == 0:
            print('windows autostart is ready')
            return True
        error_message = (
            decode_output(result.stderr).strip()
            or decode_output(result.stdout).strip()
        )
    except (OSError, subprocess.SubprocessError) as e:
        error_message = str(e)

    appdata = os.environ.get('APPDATA')
    if not appdata:
        localappdata = os.environ.get('LOCALAPPDATA')
        if localappdata:
            appdata = str(Path(localappdata).parent / 'Roaming')
    if not appdata:
        print(f'could not set autostart: {error_message}; APPDATA is missing')
        return False

    startup_folder = (
        Path(appdata) /
        'Microsoft/Windows/Start Menu/Programs/Startup'
    )
    startup_file = startup_folder / 'ScheduledUSBBackup.cmd'
    try:
        startup_folder.mkdir(parents=True, exist_ok=True)
        startup_file.write_text(
            f'@echo off\r\nstart "" /min {task_command}\r\n',
            encoding='mbcs'
        )
    except OSError as e:
        print(f'could not set autostart: {error_message}; {e}')
        return False

    print(f'task scheduler did not work, startup file was created: {startup_file}')
    return True


def main():
    append_log('application started')
    run_from_autostart = '--run' in sys.argv
    run_in_background = '--background' in sys.argv

    if '--stop' in sys.argv:
        try:
            config_dir.mkdir(parents=True, exist_ok=True)
            stop_file.touch()
            message = 'stop requested; the backup process will close shortly'
            append_log(message)
            print(message)
        except OSError as e:
            message = f'could not request stop: {e}'
            append_log(message)
            print(message)
        return

    try:
        if not setup_file.exists() and not old_setup_file.exists():
            if run_from_autostart or run_in_background:
                print('settings are missing, run the program manually first')
                return

            try:
                src_input = input('folder to back up: ').strip().strip('"')
                dst_input = input('folder on the usb drive for backups: ').strip().strip('"')
            except EOFError:
                print('setup cancelled')
                return
            if not src_input or not dst_input:
                print('both paths are required')
                return
            src_path = Path(src_input)
            dst_path = Path(dst_input)
            if not setup_function(src_path, dst_path):
                return

        data = load_setup()
    except (OSError, ValueError, KeyError) as e:
        message = f'could not load settings: {e}'
        append_log(message)
        print(message)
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
        message = 'backup process stopped'
        append_log(message)
        print(f'\n{message}')
    except Exception as e:
        message = f'unexpected backup error: {type(e).__name__}: {e}'
        append_log(message)
        print(message)
