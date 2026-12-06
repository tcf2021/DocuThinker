"""Install only the lightweight skill; leave the web app and its state untouched."""

import argparse
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "skills" / "docuthinker"


def install(destination, update=False):
    destination = Path(destination).expanduser().absolute()
    if destination.is_symlink():
        raise ValueError(
            "Destination is a symlink; select its intended directory explicitly"
        )
    destination = destination.resolve()
    if (
        destination == SOURCE
        or SOURCE in destination.parents
        or destination in SOURCE.parents
    ):
        raise ValueError(
            "Install destination must be separate from the source checkout"
        )
    if destination.exists() and not update:
        raise ValueError(
            "Skill already exists. Use --update to back it up before replacing it"
        )
    if not (SOURCE / "SKILL.md").is_file():
        raise ValueError("Run the installer from a complete DocuThinker checkout")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=".docuthinker-install-", dir=destination.parent)
    )
    backup = None
    try:
        shutil.copytree(
            SOURCE,
            staging / "docuthinker",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        if destination.exists():
            # Store backups outside the scanned skill directory to avoid duplicate names.
            backup_root = destination.parent.parent / "skill-backups"
            backup_root.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            backup = backup_root / f"docuthinker-{stamp}-{os.urandom(3).hex()}"
            destination.rename(backup)
        try:
            (staging / "docuthinker").rename(destination)
        except OSError:
            if backup:
                backup.rename(destination)
            raise
    finally:
        shutil.rmtree(staging)
    return destination, backup


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--dest", type=Path, default=Path.home() / ".hermes/skills/docuthinker"
    )
    p.add_argument("--update", action="store_true")
    args = p.parse_args()
    try:
        destination, backup = install(args.dest, args.update)
    except (ValueError, OSError) as exc:
        p.exit(2, str(exc) + "\n")
    print("Installed:", destination)
    if backup:
        print("Previous skill backup:", backup)
    print("Use /docuthinker in Hermes. Local data belongs in a separate workspace.")


if __name__ == "__main__":
    main()
