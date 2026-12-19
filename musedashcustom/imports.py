"""Consistent one-level folder discovery for the desktop and CLI."""

from pathlib import Path

MEDIA = set(
    "wav wave mp3 aac m4a m4b flac ogg oga opus wma mp4 webm mkv mov avi aif aiff ape alac mka ac3 dts caf wv m4v".split()
)


def media_files(folder):
    # Do not follow directory links or process past chart exports when scanning.
    return sorted(
        (
            entry
            for entry in folder.iterdir()
            if entry.suffix.lower()[1:] in MEDIA and entry.is_file()
        ),
        key=lambda f: (f.name.casefold(), f.name),
    )


def collect(paths):
    """Explicit files can have any extension supported by the decoder."""
    files = []
    known = set()
    for path in map(Path, paths):
        for candidate in media_files(path) if path.is_dir() else (path,):
            key = candidate.resolve()
            if key not in known:
                files.append(candidate)
                known.add(key)
    return files
