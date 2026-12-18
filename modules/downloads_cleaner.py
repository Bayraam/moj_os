from __future__ import annotations

import argparse
from pathlib import Path
import shutil

CATEGORIES: dict[str, set[str]] = {
    "Slike": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"},
    "Dokumenti": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt", ".md"},
    "Arhive": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Instalacije": {".exe", ".msi", ".dmg", ".pkg", ".deb"},
    "AudioVideo": {".mp3", ".wav", ".flac", ".mp4", ".mkv", ".mov", ".avi"},
}


def get_category(path: Path) -> str:
    ext = path.suffix.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return "Ostalo"


def unique_target_path(target_dir: Path, filename: str) -> Path:
    candidate = target_dir / filename
    if not candidate.exists():
        return candidate

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = target_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def clean_downloads(
    downloads_dir: Path | None = None,
    apply: bool = False,
    category_filter: str | None = None,
) -> list[tuple[Path, Path, str]]:
    source_dir = downloads_dir or (Path.home() / "Downloads")
    if not source_dir.exists():
        raise FileNotFoundError(f"Folder ne postoji: {source_dir}")

    category_roots = {source_dir / name for name in (*CATEGORIES.keys(), "Ostalo")}
    actions: list[tuple[Path, Path, str]] = []

    for item in sorted(source_dir.iterdir(), key=lambda p: p.name.lower()):
        if item.name.startswith(".") or item.name.endswith((".crdownload", ".part", ".tmp")):
            continue
        if item.is_dir():
            continue
        if item.parent in category_roots:
            continue

        category = get_category(item)
        if category_filter and category.lower() != category_filter.lower():
            continue

        target_dir = source_dir / category
        target_path = unique_target_path(target_dir, item.name)
        actions.append((item, target_path, category))

        if apply:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(item), str(target_path))

    return actions


def main() -> None:
    parser = argparse.ArgumentParser(description="Razvrstava fajlove iz Downloads foldera.")
    parser.add_argument(
        "--path",
        type=Path,
        default=None,
        help="Putanja do foldera (podrazumijevano: ~/Downloads)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Stvarno premjesti fajlove (bez ovoga je samo dry-run).",
    )
    args = parser.parse_args()

    actions = clean_downloads(downloads_dir=args.path, apply=args.apply)
    mode = "PRIMIJENJENO" if args.apply else "DRY-RUN"
    print(f"[{mode}] Pronadjeno fajlova za razvrstavanje: {len(actions)}")

    for src, dst, category in actions:
        print(f"  - {src.name} -> {category}/{dst.name}")

    if not args.apply and actions:
        print("\nZa stvarno premjestanje pokreni sa: --apply")


if __name__ == "__main__":
    main()
