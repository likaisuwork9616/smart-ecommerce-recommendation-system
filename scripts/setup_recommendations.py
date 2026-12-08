"""Set up the recommendation demo from the Retailrocket ZIP or two verified backups."""
import argparse
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from api.rebuilt_index import ARCHIVE, ROOT, descriptor, training_source


class SetupInProgress(RuntimeError):
    pass


@contextmanager
def setup_lock(root):
    lock_path = root / '.runtime/recommendation-setup.lock'
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open('a+b') as guard:
        guard.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(guard.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}:
                raise SetupInProgress('Recommendation setup is already running in this checkout.') from None
            raise
        yield


def install_source(archive, root):
    destination = root / ARCHIVE
    source = training_source(root)
    expected = {key: source[key] for key in ('bytes', 'sha256')}
    if destination.exists():
        if descriptor(destination) != expected:
            raise ValueError(f'Existing Retailrocket archive differs from its source receipt: {destination}')
        return
    if descriptor(archive) != expected:
        raise ValueError(f'Retailrocket archive differs from its source receipt: {archive}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.source-', dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        shutil.copyfile(archive, staged)
        if descriptor(staged) != expected:
            raise ValueError('Retailrocket archive changed during the copy')
        destination.hardlink_to(staged)


def run(python, *args):
    subprocess.run([str(python), *args], cwd=ROOT, check=True)


def setup(args):
    if args.archive is not None:
        install_source(args.archive, ROOT)

    environment = ROOT / '.venv'
    python = environment / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    if not python.is_file():
        run(sys.executable, '-m', 'venv', str(environment))
    run(python, '-m', 'pip', '--disable-pip-version-check', '--no-cache-dir', 'install', '--quiet',
        '-r', 'api/requirements.txt', '-c', 'requirements-lock.txt', 'numpy', 'httpx')
    run(python, '-m', 'pip', 'check')
    if args.restore_backups:
        run(python, '-B', '-m', 'scripts.backup_recommendation_replays', '--restore-pair',
            *(str(path) for path in args.restore_backups))
        run(python, '-m', 'scripts.verify_rebuilt_recommendation_api', '--with-visitor')
        return

    run(python, '-m', 'api.rebuilt_index', '--build')
    verify_options = []
    if args.with_replays:
        run(python, '-m', 'api.rebuilt_categories', '--build')
        run(python, '-B', '-m', 'api.rebuilt_visitors', '--build')
        verify_options.extend(('--with-categories', '--with-visitor'))
    run(python, '-m', 'scripts.verify_rebuilt_recommendation_api', *verify_options)
    if args.with_replays:
        run(python, '-B', '-m', 'scripts.rebuild_browse_acceptance_inputs')
        run(python, '-B', '-m', 'scripts.rebuild_browse_replays')
        run(python, '-B', '-m', 'scripts.rebuild_basket_replays', '--reuse-verified')
        run(python, '-B', '-m', 'scripts.rebuild_k1_replay')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--archive', type=Path, help='Copy the official Retailrocket v2 ZIP into a clean checkout')
    source.add_argument('--restore-backups', type=Path, nargs=2, metavar=('INDEX_ZIP', 'REPLAY_ZIP'),
                        help='Set up from the saved training index and August replay ZIP files')
    parser.add_argument('--with-replays', action='store_true',
                        help='Also rebuild August development replays and product category previews.')
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error('Run with Python 3.12 for the pinned project environment.')
    if args.restore_backups:
        args.restore_backups = tuple(path.resolve() for path in args.restore_backups)
        if not all(path.is_file() for path in args.restore_backups):
            parser.error('Both the index and replay backup ZIP files are required.')
    elif args.archive is None and not (ROOT / ARCHIVE).is_file():
        parser.error(f'Add the official Retailrocket v2 ZIP at {ARCHIVE.as_posix()} or pass --archive.')

    try:
        with setup_lock(ROOT):
            setup(args)
    except SetupInProgress as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
