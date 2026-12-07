"""Set up the recommendation demo from the Retailrocket ZIP or two verified backups."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from api.rebuilt_index import ARCHIVE, ROOT, descriptor, training_source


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
        index_backup, replay_backup = (path.resolve() for path in args.restore_backups)
        if not index_backup.is_file() or not replay_backup.is_file():
            parser.error('Both the index and replay backup ZIP files are required.')
    elif args.archive is not None:
        install_source(args.archive, ROOT)
    elif not (ROOT / ARCHIVE).is_file():
        parser.error(f'Add the official Retailrocket v2 ZIP at {ARCHIVE.as_posix()} or pass --archive.')

    environment = ROOT / '.venv'
    python = environment / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    if not python.is_file():
        run(sys.executable, '-m', 'venv', str(environment))
    run(python, '-m', 'pip', '--disable-pip-version-check', '--no-cache-dir', 'install', '--quiet',
        '-r', 'api/requirements.txt', '-c', 'requirements-lock.txt', 'numpy', 'httpx')
    run(python, '-m', 'pip', 'check')
    if args.restore_backups:
        run(python, '-B', '-m', 'scripts.backup_recommendation_replays', '--check-pair',
            str(index_backup), str(replay_backup))
        run(python, '-m', 'api.rebuilt_index', '--restore', str(index_backup), '--reuse-verified')
        run(python, '-B', '-m', 'scripts.backup_recommendation_replays', '--restore', str(replay_backup))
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


if __name__ == '__main__':
    main()
