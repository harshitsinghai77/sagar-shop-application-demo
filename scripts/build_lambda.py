"""Build and verify infra/build/api.zip: the Lambda code, backend/*.py only.

Run from the repo root: python -m scripts.build_lambda
"""

import re
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
ZIP_PATH = REPO_ROOT / "infra" / "build" / "api.zip"
REQUIRED = ("backend/app.py", "backend/routes.py")
ENTRY_RE = re.compile(r"backend/[^/]+\.py")
# 1980-01-01 is the earliest date a zip can store, so rebuilds from the same source are byte-identical.
FIXED_TIME = (1980, 1, 1, 0, 0, 0)


class BuildError(Exception):
    pass


def build() -> None:
    files = sorted(p for p in BACKEND_DIR.glob("*.py") if p.is_file())
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(f"backend/{path.name}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())


def verify() -> list[zipfile.ZipInfo]:
    with zipfile.ZipFile(ZIP_PATH) as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        for name in names:
            if not ENTRY_RE.fullmatch(name):
                raise BuildError(f"unexpected entry {name!r}, only backend/<name>.py is allowed")
        missing = [name for name in REQUIRED if name not in names]
        if missing:
            raise BuildError(f"missing required entries: {', '.join(missing)}")
        for name in names:
            try:
                compile(zf.read(name), name, "exec")  # also checks the CRC of each member
            except SyntaxError as exc:
                raise BuildError(f"syntax error in {exc.filename}, line {exc.lineno}: {exc.msg}") from exc
    return infos


def main() -> int:
    try:
        build()
        infos = verify()
    except (BuildError, zipfile.BadZipFile, OSError) as exc:
        ZIP_PATH.unlink(missing_ok=True)
        print(f"build_lambda: FAILED: {exc}", file=sys.stderr)
        return 1
    for info in infos:
        print(f"{info.filename:<28} {info.file_size:>8} bytes")
    total = sum(i.file_size for i in infos)
    print(f"{len(infos)} files, {total} bytes uncompressed, {ZIP_PATH.stat().st_size} bytes zipped: {ZIP_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
