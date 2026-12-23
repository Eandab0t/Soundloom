"""Folder organizer - renders templates, handles duplicates, moves files.

File flow:
    Download staging (temp) → Processing (temp) → Library (final)

download_path = staging area for new downloads before processing
library_path  = final organized library root
"""
import logging
import os
import re
import shutil
import uuid
from pathlib import Path

from ..errors import ValidationError
from ..validation import validate_folder_template, sanitize_filename, validate_absolute_path

logger = logging.getLogger(__name__)


def render_template(template: str, metadata: dict) -> str:
    """Render a folder template string with metadata variables."""
    safe = {k: _sanitize(v) for k, v in metadata.items()}
    result = template
    for key, val in safe.items():
        result = result.replace(f"{{{key}}}", val or "Unknown")
    result = re.sub(r"\{[^}]+\}", "Unknown", result)
    # Templates are often written with Windows separators ("{artist}\\{album}"). On POSIX a
    # backslash is a legal filename character, so an unnormalised template put every track
    # in the library root under a literal "Artist\\Album" name and disabled duplicate
    # detection. Metadata values are already stripped of backslashes by _sanitize().
    result = result.replace("\\", "/")
    return result


def _sanitize(name) -> str:
    """Remove or replace characters that are invalid in file paths.

    Metadata values are not all strings - track_number and disc_number are
    ints, duration is a float - so coerce before doing string surgery.
    """
    if not name:
        return ""
    name = str(name)
    invalid = '<>:"/\\|?*'
    for ch in invalid:
        name = name.replace(ch, "")
    name = name.strip(". ")
    return name[:200] if name else ""


async def organize_file(source_path: str, metadata: dict, library_path: str,
                        folder_template: str,
                        duplicate_policy: str = "keep_separate",
                        download_path: str = "") -> str:
    """Move processed file to its organized location in the library.

    Args:
        source_path: Path to the processed file (tagged, converted).
        metadata: Track metadata dict for template rendering.
        library_path: Library root (final destination).
        folder_template: Template like '{album_artist}/{album}/{title}.{format}'.
        duplicate_policy: skip / overwrite / keep_separate.
        download_path: Staging area (unused for final placement, kept for API compat).

    Returns:
        Final path in the library.
    """
    if not source_path or not Path(source_path).exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    # Defense in depth: settings validates library_path as absolute, but this
    # function is also reachable directly. A relative library root would make
    # every placement resolve against the CWD instead of the user's library.
    try:
        library_path = validate_absolute_path(library_path, "library_path")
    except ValidationError as e:
        raise ValueError(str(e)) from e

    ext = Path(source_path).suffix
    rel_path = render_template(folder_template, metadata)
    final_dir = Path(library_path) / Path(rel_path).parent
    final_dir.mkdir(parents=True, exist_ok=True)

    final_name = Path(rel_path).stem + ext
    final_path = final_dir / final_name

    if final_path.exists():
        if duplicate_policy == "skip":
            logger.info(f"Skipping duplicate: {final_path}")
            return str(final_path)
        elif duplicate_policy == "overwrite":
            final_path.unlink()
        else:
            counter = 1
            while final_path.exists():
                stem = Path(rel_path).stem
                final_path = final_dir / f"{stem} ({counter}){ext}"
                counter += 1

    _atomic_move(source_path, str(final_path))
    logger.info(f"Organized: {final_path}")
    return str(final_path)


def _atomic_move(src: str, dst: str) -> None:
    """Move a finished file into the library without ever exposing a partial file.

    os.replace() is atomic when source and destination share a volume. When the
    staging temp dir and the library are on different drives, copy to a hidden
    sibling first, then os.replace() that complete file over the destination —
    the destination path only ever gains a fully written file.
    """
    src_p, dst_p = Path(src), Path(dst)
    try:
        os.replace(str(src_p), str(dst_p))
    except OSError:
        # Cross-volume: stage a complete copy next to the destination, then
        # atomically swap it in.
        staging = dst_p.with_name(f".{dst_p.stem}.{uuid.uuid4().hex[:8]}.part")
        try:
            shutil.copy2(str(src_p), str(staging))
            os.replace(str(staging), str(dst_p))
        finally:
            if staging.exists():
                staging.unlink(missing_ok=True)


def preview_path(metadata: dict, library_path: str, folder_template: str) -> str:
    """Preview where a file would be organized without moving anything."""
    rel_path = render_template(folder_template, metadata)
    return str(Path(library_path) / rel_path)
