"""Iterate the original per-game gzip payloads in seed order."""

from zipfile import ZipFile


def game_blobs(folder):
    packed = folder / "games.zip"
    if packed.exists():
        with ZipFile(packed) as archive:
            for name in sorted(archive.namelist()):
                yield archive.read(name)
    else:
        for path in sorted(folder.glob("*.gz")):
            yield path.read_bytes()
