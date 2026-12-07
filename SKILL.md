---
name: privacy-exif-stripper-starter
description: Use to strip JPEG metadata and all PNG text, EXIF, and timestamp chunks, or preview local regex filename changes.
---

# privacy-exif-stripper-starter

- Inspect first with `python3 scripts/strip_metadata.py IMAGE [IMAGE ...]`.
- PNG stripping removes every text chunk (`tEXt`, `zTXt`, `iTXt`) plus `eXIf` and `tIME`. It preserves PNG image data, transparency, and color information.
- Use `--output-dir DIR` for separate copies. Use `--in-place` when replacing the originals is requested. Report any per-file errors.
- Preview filenames with `python3 scripts/rename_preview.py DIRECTORY PATTERN REPLACEMENT`. The command prints a dry run and reports collisions.
- Run from the repository root with Python 3.9 or later.
