"""unpack.py: from a verified download to the files we want.

``take`` copies single programs out of an archive by their file name. It reads the bytes and writes them under a name of
our own, so a path inside the archive can never decide where something lands. ``tree`` unpacks a whole archive (Node,
ollama) through the contained extractors. Pure standard library.
"""
from __future__ import annotations

import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Sequence

import places
from lib import platform as plat  # places put hooks/ on sys.path
from safe_fetch import extract_prefix, extract_zip_prefix

_TAR = (".tar.gz", ".tgz", ".tar.xz")


def _copy(src, out: Path) -> None:
    with open(out, "wb") as fh:
        shutil.copyfileobj(src, fh)
    out.chmod(0o755)


def take(archive: Path, names: Sequence[str], dest: Path) -> list[Path]:
    """The programs ``names`` from ``archive`` (or the archive itself when it is a bare program) in ``dest``."""
    dest.mkdir(parents=True, exist_ok=True)
    want = {places.exe(n) for n in names}
    out: list[Path] = []
    if archive.name.endswith(_TAR):
        with tarfile.open(archive) as tar:
            for m in tar:
                name = PurePosixPath(m.name).name
                if m.isfile() and name in want and (src := tar.extractfile(m)) is not None:
                    _copy(src, dest / name)
                    out.append(dest / name)
    elif archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                name = PurePosixPath(info.filename.replace("\\", "/")).name
                if not info.is_dir() and name in want:
                    with z.open(info) as src:
                        _copy(src, dest / name)
                    out.append(dest / name)
    else:
        target = dest / places.exe(names[0])
        with open(archive, "rb") as src:
            _copy(src, target)
        out.append(target)
    lost = want - {p.name for p in out}
    if lost:
        raise OSError(f"{archive.name} holds no {', '.join(sorted(lost))}")
    return out


def tree(archive: Path, dest: Path, strip: int = 1) -> None:
    """The whole archive under ``dest``, without its ``strip`` leading folders."""
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            extract_zip_prefix(z, dest, strip=strip)
    elif archive.name.endswith(_TAR):
        with tarfile.open(archive) as tar:
            extract_prefix(tar, dest, strip=strip, skip_top_files=False)
    elif archive.name.endswith(".tar.zst"):
        _zst_tree(archive, dest, strip)
    else:
        raise OSError(f"unknown archive {archive.name}")


def _zst_tree(archive: Path, dest: Path, strip: int) -> None:
    """zstd: the standard library from Python 3.14, else the ``zstd`` program, else our own uv."""
    try:
        from compression import zstd  # noqa: PLC0415
        with zstd.open(archive, "rb") as fh, tarfile.open(fileobj=fh, mode="r|") as tar:
            extract_prefix(tar, dest, strip=strip, skip_top_files=False)
        return
    except ImportError:
        pass
    if places.which("zstd"):
        proc = subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE)  # noqa: S603,S607
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            extract_prefix(tar, dest, strip=strip, skip_top_files=False)
        if proc.wait() != 0:
            raise OSError("zstd could not read the archive")
        return
    cp = plat.run(["uv", "run", "--no-project", "--python", "3.14", "python", str(Path(__file__)),
                   str(archive), str(dest), str(strip)], timeout=1800)
    if cp.returncode != 0:
        raise OSError(f"no way to read .zst here (uv rc={cp.returncode})")


if __name__ == "__main__":  # the uv route above: this file again, under a Python that knows zstd
    import sys
    _zst_tree(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
