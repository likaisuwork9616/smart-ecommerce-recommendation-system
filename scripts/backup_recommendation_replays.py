"""Archive local recommendation replays, check backup pairs, or restore verified files."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from api import rebuilt_categories, rebuilt_index, rebuilt_visitors
from scripts import k1_recency_replay, rebuild_browse_acceptance_inputs, rebuild_browse_replays
from scripts.cart_replay_examples import load_verified_examples
from scripts.rebuild_basket_replays import GROUPS
from scripts.score_recommendation_acceptance import FREEZE, require


ROOT = rebuilt_index.ROOT
MANIFEST = "replay-backup.json"
RUNTIME = Path(".runtime")
EXAMPLES = (k1_recency_replay, *GROUPS.values())
CORE_FILES = (
    rebuilt_visitors.DIRECTORY / rebuilt_visitors.DATABASE, rebuilt_visitors.DIRECTORY / rebuilt_visitors.RECEIPT,
    rebuild_browse_acceptance_inputs.DIRECTORY / rebuild_browse_acceptance_inputs.DATABASE,
    rebuild_browse_acceptance_inputs.DIRECTORY / rebuild_browse_acceptance_inputs.RECEIPT,
    rebuild_browse_replays.DIRECTORY / rebuild_browse_replays.REPLAY,
    rebuild_browse_replays.DIRECTORY / rebuild_browse_replays.RECEIPT,
    *(Path(group.EXAMPLES) for group in EXAMPLES),
)
CATEGORY_FILES = (rebuilt_categories.DIRECTORY / rebuilt_categories.DATABASE,
                  rebuilt_categories.DIRECTORY / rebuilt_categories.RECEIPT)
PUBLIC_EVIDENCE = (
    rebuilt_index.SOURCE_REPORT, rebuilt_visitors.REPORT, FREEZE.relative_to(ROOT),
    Path(rebuild_browse_replays.K1_REPORT), Path(rebuild_browse_replays.RECENCY_REPORT),
    *(Path(name) for group in EXAMPLES for name in (group.REPORT, group.RECEIPT)),
)


def file_list(include_categories):
    return CORE_FILES + (CATEGORY_FILES if include_categories else ())


def check_runtime(root, include_categories):
    rebuilt_visitors.load(root)
    rebuild_browse_replays.load_replays(root)
    for group in EXAMPLES:
        load_verified_examples(root, group.REPORT, group.RECEIPT, group.EXAMPLES)
    if include_categories:
        rebuilt_categories.check(root, root / rebuilt_categories.DIRECTORY)


def archive_manifest(archive, root):
    receipt = json.loads(archive.read(MANIFEST))
    categories = receipt["category_preview_included"]
    files = receipt["files"]
    require(receipt["version"] == 1 and type(categories) is bool and receipt["source"] == rebuilt_index.training_source(root),
            "Replay backup source or schema differs")
    names = sorted(path.as_posix() for path in file_list(categories))
    require(sorted(files) == names and sorted(archive.namelist()) == sorted([*names, MANIFEST]),
            "Unexpected file in the replay backup")
    for name in names:
        record = files[name]
        require(type(record["bytes"]) is int and archive.getinfo(name).file_size == record["bytes"],
                "Replay backup member size differs")
        with archive.open(name) as stream:
            require(file_digest(stream, "sha256").hexdigest() == record["sha256"], "Replay backup member SHA-256 differs")
    return receipt


def verify_pair(index_path, replay_path, root=ROOT):
    with ZipFile(index_path) as index_archive, ZipFile(replay_path) as replay_archive:
        index = rebuilt_index.archive_manifest(index_archive, root)
        replay = archive_manifest(replay_archive, root)
    require(index["source"] == replay["source"], "Recommendation backups refer to different source releases")
    return {
        "index_files": len(index["files"]), "replay_files": len(replay["files"]),
        "category_preview_included": replay["category_preview_included"], "source_sha256": index["source"]["sha256"],
    }


def backup(destination, root=ROOT):
    include_categories = (root / CATEGORY_FILES[1]).is_file()
    check_runtime(root, include_categories)
    files = file_list(include_categories)
    receipt = {"version": 1, "source": rebuilt_index.training_source(root), "category_preview_included": include_categories,
               "files": {path.as_posix(): rebuilt_index.descriptor(root / path) for path in files}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        with ZipFile(destination) as archive:
            require(archive_manifest(archive, root) == receipt, "Existing replay backup contains a different runtime revision")
        return receipt
    with TemporaryDirectory(prefix=".replay-backup-", dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        with ZipFile(staged, "x", compression=ZIP_DEFLATED, compresslevel=1) as archive:
            for path in files:
                rebuilt_index.write_backup_file(archive, path.as_posix(), root / path)
            with archive.open(MANIFEST, "w") as entry:
                entry.write(rebuilt_index.canonical(receipt))
        with ZipFile(staged) as archive:
            require(archive_manifest(archive, root) == receipt, "Replay backup changed during writing")
        destination.hardlink_to(staged)
    return receipt


def restore(source, root=ROOT, *, index_archive=None):
    root = root.resolve()
    runtime = (root / RUNTIME).resolve()
    require(runtime.is_relative_to(root), "Replay restore staging must stay in the project")
    runtime.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".restore-replays-", dir=runtime) as temporary, ZipFile(source) as archive:
        stage = Path(temporary)
        receipt = archive_manifest(archive, root)
        files = file_list(receipt["category_preview_included"])
        for path in files:
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(path.as_posix()) as stream, target.open("xb") as out:
                shutil.copyfileobj(stream, out, length=1024 * 1024)
            require(rebuilt_index.descriptor(target) == receipt["files"][path.as_posix()], "Extracted replay member differs")
        for path in PUBLIC_EVIDENCE:
            (stage / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, stage / path)
        check_runtime(stage, receipt["category_preview_included"])
        pending = []
        for path in files:
            target = (root / path).resolve()
            require(target.is_relative_to(root), "Replay restore target escaped the project")
            expected = receipt["files"][path.as_posix()]
            if target.exists():
                require(rebuilt_index.descriptor(target) == expected, f"Existing file differs at {path.as_posix()}")
            else:
                pending.append((path, target))
        if index_archive is not None:
            rebuilt_index.restore(index_archive, root, reuse_verified=True)
        for path, target in pending:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.hardlink_to(stage / path)
            except FileExistsError:
                require(rebuilt_index.descriptor(target) == receipt["files"][path.as_posix()],
                        f"Existing file differs at {path.as_posix()}")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--backup", type=Path)
    action.add_argument("--restore", type=Path)
    action.add_argument("--check-pair", type=Path, nargs=2, metavar=("INDEX_ZIP", "REPLAY_ZIP"),
                        help="Verify both backup ZIPs against the published source and their file digests.")
    action.add_argument("--restore-pair", type=Path, nargs=2, metavar=("INDEX_ZIP", "REPLAY_ZIP"),
                        help="Verify replay files and local conflicts before restoring both backups.")
    args = parser.parse_args()
    if args.check_pair:
        print(json.dumps(verify_pair(*args.check_pair), indent=2))
        return
    if args.restore_pair:
        index_archive, replay_archive = args.restore_pair
        receipt = restore(replay_archive, index_archive=index_archive)
    else:
        receipt = backup(args.backup) if args.backup is not None else restore(args.restore)
    print(json.dumps({"verified_files": len(receipt["files"]), "category_preview_included": receipt["category_preview_included"]}, indent=2))


if __name__ == "__main__":
    main()
