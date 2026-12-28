"""python -m app.cli make-admin EMAIL | download-models [NAME ...]"""

import argparse
import hashlib
import shutil
import sys
import tarfile
from pathlib import Path

import httpx
from sqlalchemy import select

from .config import get_settings
from .db import new_session
from .engines.catalog import PACKS, Pack
from .engines.local import installed, pack_path
from .models import User


def make_admin(email: str) -> int:
    with new_session() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            print(f"No account uses {email}. Sign up in the app first.", file=sys.stderr)
            return 1
        user.role = "admin"
        db.commit()
    print(f"{email} is now an administrator.")
    return 0


def _fetch(url: str, sha256: str, dest: Path) -> None:
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, dest.open("wb") as f:
        r.raise_for_status()
        for block in r.iter_bytes(1024 * 1024):
            digest.update(block)
            f.write(block)
    if digest.hexdigest() != sha256:
        raise RuntimeError("the download does not match its expected checksum")


def _download(pack: Pack) -> None:
    root = get_settings().model_root
    root.mkdir(parents=True, exist_ok=True)
    staging = root / f".{pack.id}.unpack"
    shutil.rmtree(staging, ignore_errors=True)
    part = root / f".{pack.id}.part"
    try:
        # Put together aside and moved into place, so an interrupted run never looks installed.
        if pack.files:
            staging.mkdir()
            for name, sha256 in pack.files:
                _fetch(pack.url + name, sha256, staging / name.rsplit("/", 1)[-1])
            staging.replace(pack_path(pack))
            return
        _fetch(pack.url, pack.sha256, part)
        if pack.url.endswith(".onnx"):
            part.replace(pack_path(pack))
        else:
            with tarfile.open(part) as tar:
                tar.extractall(staging, filter="data")  # noqa: S202
            (staging / pack.id).replace(pack_path(pack))
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)


def download_models(names: list[str]) -> int:
    failed = False
    for pack in PACKS:
        if names and not any(n in pack.id for n in names):
            continue
        if installed(pack):
            print(f"{pack.id}: already here")
            continue
        print(f"{pack.id}: downloading {pack.size_mb} MB", flush=True)
        try:
            _download(pack)
        except (httpx.HTTPError, OSError, RuntimeError, tarfile.TarError) as e:
            print(f"{pack.id}: failed, {e}", file=sys.stderr)
            failed = True
    return int(failed)


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("make-admin").add_argument("email")
    sub.add_parser("download-models").add_argument("names", nargs="*")
    args = p.parse_args()
    return make_admin(args.email) if args.command == "make-admin" else download_models(args.names)


if __name__ == "__main__":
    sys.exit(main())
