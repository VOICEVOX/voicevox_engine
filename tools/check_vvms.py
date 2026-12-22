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

    model_fields = {
        ("talk", "predict_duration"),
        ("talk", "predict_intonation"),
        ("talk", "decode"),
        ("streaming_talk", "predict_duration"),
        ("streaming_talk", "predict_intonation"),
        ("streaming_talk", "generate_full_intermediate"),
        ("streaming_talk", "render_audio_segment"),
        ("singing_teacher", "predict_sing_consonant_length"),
        ("singing_teacher", "predict_sing_f0"),
        ("singing_teacher", "predict_sing_volume"),
        ("frame_decode", "sf_decode"),
    }
    has_vv_bin = False
    for domain_name, domain in manifest.items():
        if not isinstance(domain, dict):
            continue
        for operation, model in domain.items():
            if operation == "style_id_to_inner_voice_id" or not isinstance(model, dict):
                continue
            model_type = model.get("type")
            if model_type == "onnx":
                raise ValueError(
                    f"{vvm_path.name} の {domain_name}.{operation} が onnx 形式です。"
                )
            if model_type == "vv_bin" and (domain_name, operation) in model_fields:
                has_vv_bin = True

    if not has_vv_bin:
        raise ValueError(f"{vvm_path.name} に vv_bin 形式のモデルが見つかりません。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vvm_dir", type=Path, required=True)
    args = parser.parse_args()
    _check_vvms(args.vvm_dir)
