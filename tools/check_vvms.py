"""製品版に同梱する VVM のファイル形式を確認する。"""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile


def _check_vvms(vvm_dir: Path) -> None:
    vvm_paths = sorted(vvm_dir.rglob("*.vvm"))
    if len(vvm_paths) == 0:
        raise ValueError("同梱する VVM が見つかりません。")

    for vvm_path in vvm_paths:
        _check_vvm(vvm_path)


def _check_vvm(vvm_path: Path) -> None:
    with ZipFile(vvm_path) as vvm:
        manifest: dict[str, object] = json.loads(vvm.read("manifest.json"))

    has_vv_bin = False
    for domain_name, domain in manifest.items():
        if not isinstance(domain, dict):
            continue

        for operation, file in domain.items():
            if not isinstance(file, dict) or "type" not in file:
                continue

            file_type = file["type"]
            if file_type == "vv_bin":
                has_vv_bin = True
            else:
                raise ValueError(
                    f"{vvm_path.name} の {domain_name}.{operation} が vv_bin 形式ではありません。"
                )

    if not has_vv_bin:
        raise ValueError(f"{vvm_path.name} に vv_bin 形式のファイルが見つかりません。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vvm_dir", type=Path, required=True)
    args = parser.parse_args()
    _check_vvms(args.vvm_dir)
