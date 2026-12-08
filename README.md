# Privacy EXIF Stripper Starter

> **Live browser demo & full guide (zero upload):** [https://skill.knowhy.net/skills/privacy-photo-file-toolkit/](https://skill.knowhy.net/skills/privacy-photo-file-toolkit/) · [All 12 Offline Skills](https://skill.knowhy.net/)

Strip local JPEG metadata and all PNG text, EXIF, and timestamps, then preview regex filename changes.

![Photo metadata preview in the Privacy Photo and File Toolkit](assets/preview.png)

The screenshot shows the companion Pro Kit. This starter runs locally with Python 3.9 or later and uses only the standard library.

## Quick start

Run these commands from the cloned repository.

```sh
python3 scripts/strip_metadata.py samples/with-metadata.jpg samples/with-metadata.png
python3 scripts/strip_metadata.py samples/with-metadata.jpg samples/with-metadata.png --output-dir output
python3 scripts/rename_preview.py samples/rename 'IMG_(\d+)' 'Photo-\1'
```

```text
with-metadata.jpg: Found 1 metadata blocks (EXIF/GPS)
with-metadata.png: Found 1 metadata blocks (PNG iTXt)
with-metadata.jpg: Removed 1 metadata blocks (EXIF/GPS)
with-metadata.png: Removed 1 metadata blocks (PNG iTXt)
"IMG_0001.txt" -> "Photo-0001.txt"
"IMG_0002.txt" -> "Photo-0002.txt"
2 planned renames
```

## Commands

- `strip_metadata.py IMAGE [IMAGE ...]` inspects JPEG and PNG files by default. Use `--in-place` for per-file replacement or `-o DIR` to create copies with the original filenames. Output filenames must be distinct and available. The tool reports errors per file and continues with the other inputs.
- JPEG stripping targets EXIF and standard or extended XMP APP1 segments and IPTC or Photoshop APP13 segments. PNG stripping removes all text chunks (`tEXt`, `zTXt`, and `iTXt`), including fields such as Author, Comment, and Software. It also removes EXIF (`eXIf`) and modification timestamps (`tIME`). Compressed image data, palettes, transparency, color profiles, and pixel dimensions are preserved. Removing EXIF can change how viewers orient a photo.
- `rename_preview.py DIRECTORY PATTERN REPLACEMENT [--ignore-case]` previews non-recursive changes for regular files. It accepts Python regex groups and replacement backreferences and returns an error on filename collisions, including case and Unicode normalization collisions.
- Both commands support `--help`. Exit 0 means success. Exit 2 means invalid input or an I/O error. Run the tests with `python3 -m unittest discover -s tests -v`.

## Feature comparison

| Feature | Free MIT Starter | Privacy Photo & Batch File Toolkit v1.1 ($4) |
| --- | --- | --- |
| Photos | Local JPEG and PNG metadata inspection and stripping | Visual photo redaction studio |
| Filenames | Dry-run regex preview | Batch rename with rollback manifest |
| Languages (v1.1) | English CLI | Built-in 6-language offline UI (EN / 日本語 / 简体中文 / 繁體中文 / Español / Deutsch) |
| Data and automation | Two local commands | CSV and XLSX diff, offline browser studio, and four AI skills |

[Free interactive browser demo](https://knowhy.itch.io/privacy-photo-file-toolkit) · [$4 Full Kit v1.1 on Gumroad](https://orientai.gumroad.com/l/privacy-photo-file-toolkit) · [$4 on Ko-fi](https://ko-fi.com/s/1c09626c7a) · [$19 8-in-1 Complete Bundle v1.1 (Save 51%)](https://orientai.gumroad.com/l/knowhy-complete-bundle) ([Ko-fi](https://ko-fi.com/s/416e113a4d) · [itch.io](https://itch.io/s/230808/knowhy-studio-complete-offline-bundle-8-in-1))

## License

[MIT](LICENSE)
