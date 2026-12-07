#!/usr/bin/env python3
"""Preview regex filename changes for files in a single directory."""

import argparse
from collections import Counter
import json
import re
import sys
import unicodedata
from pathlib import Path


def filename_key(name):
    return unicodedata.normalize("NFC", name.casefold())


def plan_names(directory, pattern, replacement):
    entries = sorted(directory.iterdir(), key=lambda path: path.name)
    occupied = Counter(filename_key(path.name) for path in entries)
    proposed = set()
    preview = []
    # Validate backreferences even if the directory has no matching files.
    pattern.sub(replacement, "")
    for path in entries:
        if path.is_symlink() or not path.is_file():
            continue
        new = pattern.sub(replacement, path.name)
        if new == path.name:
            continue
        if new in ("", ".", "..") or any(char in new for char in '/\\\0'):
            raise ValueError(f"replacement for {path.name!r} must be a single filename")
        key = filename_key(new)
        original = filename_key(path.name)
        if occupied[key] > (key == original) or key in proposed:
            raise ValueError(f"filename collision for {new!r}")
        proposed.add(key)
        preview.append((path.name, new))
    return preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory to preview")
    parser.add_argument("pattern", help="Python regex matched against each filename")
    parser.add_argument("replacement", help="Python regex replacement, including backreferences")
    parser.add_argument("-i", "--ignore-case", action="store_true", help="match without case sensitivity")
    args = parser.parse_args()
    try:
        pattern = re.compile(args.pattern, re.IGNORECASE if args.ignore_case else 0)
        preview = plan_names(args.directory, pattern, args.replacement)
    except (OSError, ValueError, re.error, RecursionError, IndexError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    for old, new in preview:
        print(f"{json.dumps(old)} -> {json.dumps(new)}")
    print(f"{len(preview)} planned renames")
    return 0


if __name__ == "__main__":
    sys.exit(main())
