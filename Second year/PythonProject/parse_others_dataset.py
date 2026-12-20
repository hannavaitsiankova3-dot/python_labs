from pathlib import Path

source_root = Path("caltech-101/caltech-101")          # Папка с исходными классами
target_other = Path("dataset/Other")  # Куда сложить всё для класса "Другое"
target_other.mkdir(parents=True, exist_ok=True)

exclude_keywords = ("cat", "dog", "feline", "canine", "dalmatian", "Leopards")

copied = 0
for class_dir in source_root.iterdir():
    if not class_dir.is_dir():
        continue
    name_low = class_dir.name.lower()
    if any(k in name_low for k in exclude_keywords):
        continue

    for img_path in class_dir.glob("*"):
        if img_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            # Уникальное имя, чтобы файлы с одинаковыми именами из разных папок не перезаписались
            dst_name = f"{class_dir.name}_{img_path.name}"
            copied += 1

print(f"Скопировано изображений в Other: {copied}")