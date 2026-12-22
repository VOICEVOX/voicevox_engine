"""製品版に同梱する VVM のモデル形式を確認する。"""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile


def _check_vvms(vvm_dir: Path) -> None:
    vvm_paths = sorted(
        vvm_dir.rglob("*.vvm", case_sensitive=False, recurse_symlinks=True)
    )
    if len(vvm_paths) == 0:
        raise ValueError("同梱する VVM が見つかりません。")

    for vvm_path in vvm_paths:
        _check_vvm(vvm_path)


def _check_vvm(vvm_path: Path) -> None:
    with ZipFile(vvm_path) as vvm:
        manifest: dict[str, object] = json.loads(vvm.read("manifest.json"))

    has_model = False
    for domain_name, domain in manifest.items():
        if not isinstance(domain, dict):
            continue
        for operation, model in domain.items():
            if operation == "style_id_to_inner_voice_id":
                continue
            if not isinstance(model, dict) or model.get("type") != "vv_bin":
                raise ValueError(
                    f"{vvm_path.name} の {domain_name}.{operation} は製品版用のモデル形式ではありません。"
                )
            has_model = True

    if not has_model:
        raise ValueError(f"{vvm_path.name} にモデルが見つかりません。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vvm_dir", type=Path, required=True)
    args = parser.parse_args()
    _check_vvms(args.vvm_dir)
