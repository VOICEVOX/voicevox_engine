"""CoreWrapper のモック"""

import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ...core.core_wrapper import CoreWrapper


def _softsign(x: float) -> float:
    """値を -1 から 1 の範囲に収める。"""
    return x / (1 + abs(x))


class MockCoreWrapper(CoreWrapper):
    """`CoreWrapper` Mock"""

    def __init__(
        self,
        use_gpu: bool = False,
        core_dir: Path | None = None,
        cpu_num_threads: int = 0,
        load_all_models: bool = False,
    ) -> None:
        """コアを利用可能にする。"""
        self.default_sampling_rate = 24000
        self.default_song_sampling_rate = 48000
        self.audio_feature_margin_width = 14
        self.audio_feature_dimension = 80

    def metas(self) -> str:
        """キャラクターメタ情報を文字列として取得する。"""
        return json.dumps(
            [
                # トーク２つ・ハミング２つ
                {
                    "name": "dummy1",
                    "styles": [
                        {"name": "style0", "id": 0},
                        {"name": "style1", "id": 2},
                        {"name": "style2", "id": 4, "type": "frame_decode"},
                        {"name": "style3", "id": 6, "type": "frame_decode"},
                    ],
                    "speaker_uuid": "7ffcb7ce-00ec-4bdc-82cd-45a8889e43ff",
                    "version": "mock",
                },
                # ストリーミングトーク２つ・ハミング１つ・ソング１つ
                {
                    "name": "dummy2",
                    "styles": [
                        {"name": "style0", "id": 1, "type": "streaming_talk"},
                        {"name": "style1", "id": 3, "type": "streaming_talk"},
                        {"name": "style2", "id": 5, "type": "frame_decode"},
                        {"name": "style3", "id": 7, "type": "sing"},
                    ],
                    "speaker_uuid": "388f246b-8c41-4ac1-8e2d-5d79f3ff56d9",
                    "version": "mock",
                },
                # トーク１つ
                {
                    "name": "dummy3",
                    "styles": [
                        {"name": "style0", "id": 8},
                    ],
                    "speaker_uuid": "35b2c544-660e-401e-b503-0e14c635303a",
                    "version": "mock",
                },
                # ソング１つ
                {
                    "name": "dummy4",
                    "styles": [
                        {"name": "style0", "id": 9, "type": "sing"},
                    ],
                    "speaker_uuid": "b1a81618-b27b-40d2-b0ea-27a9ad408c4b",
                    "version": "mock",
                },
            ]
        )

    def yukarin_s_forward(
        self, length: int, phoneme_list: NDArray[np.int64], style_id: NDArray[np.int64]
    ) -> NDArray[np.float32]:
        """音素系列サイズ・音素ID系列・スタイルIDから音素長系列を生成する"""
        # TODO: トークスタイル以外はエラーにする

        result = []
        # mockとしての適当な処理、特に意味はない
        for i in range(length):
            result.append(round((phoneme_list[i] * 0.0625 + style_id).item(), 2))
        return np.array(result, dtype=np.float32)

    def yukarin_sa_forward(
        self,
        length: int,
        vowel_phoneme_list: NDArray[np.int64],
        consonant_phoneme_list: NDArray[np.int64],
        start_accent_list: NDArray[np.int64],
        end_accent_list: NDArray[np.int64],
        start_accent_phrase_list: NDArray[np.int64],
        end_accent_phrase_list: NDArray[np.int64],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """モーラ系列サイズ・母音系列・子音系列・アクセント位置・アクセント句区切り・スタイルIDからモーラ音高系列を生成する"""
        assert length > 1, "前後無音を必ず付与しなければならない"

        # TODO: トークスタイル以外はエラーにする

        result = []
        # mockとしての適当な処理、特に意味はない
        for i in range(length):
            result.append(
                round(
                    (
                        (
                            vowel_phoneme_list[0][i]
                            + consonant_phoneme_list[0][i]
                            + start_accent_list[0][i]
                            + end_accent_list[0][i]
                            + start_accent_phrase_list[0][i]
                            + end_accent_phrase_list[0][i]
                        )
                        * 0.0625
                        + style_id
                    ).item(),
                    2,
                )
            )
        return np.array(result, dtype=np.float32)[np.newaxis]

    def decode_forward(
        self,
        length: int,
        phoneme_size: int,
        f0: NDArray[np.float32],
        phoneme: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """フレーム長・音素種類数・フレーム音高・フレーム音素onehot・スタイルIDからダミー音声波形を生成する"""
        # TODO: トークスタイル以外はエラーにする

        # 入力値を反映し、長さが 256 倍であるダミー配列を出力する
        result: list[float] = []
        for i in range(length):
            value = (
                _softsign(f0[i, 0])
                + _softsign(np.where(phoneme[i] == 1)[0].item() / phoneme_size)
                + _softsign(style_id.item())
            ) / 3
            result += [value] * 256
        return np.array(result, dtype=np.float32)

    def generate_full_intermediate(
        self,
        length: int,
        phoneme_size: int,
        f0: NDArray[np.float32],
        phoneme: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """フレームごとの音素と音高から音声特徴量を生成する。"""
        output = np.zeros(
            (
                length + 2 * self.audio_feature_margin_width,
                self.audio_feature_dimension,
            ),
            dtype=np.float32,
        )
        for i in range(length):
            output[i + self.audio_feature_margin_width, :] = (
                _softsign(f0[i, 0])
                + _softsign(np.where(phoneme[i] == 1)[0].item() / phoneme_size)
                + _softsign(style_id.item())
            ) / 3
        return output

    def render_audio_segment(
        self,
        length: int,
        audio_feature: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """音声特徴量とスタイル ID から音声波形を生成する。"""
        output = np.zeros((length * 256,), dtype=np.float32)
        for i in range(length):
            output[i * 256 : (i + 1) * 256] = audio_feature[i, 0]
        return output

    @property
    def has_sing_v2_api(self) -> bool:
        """ソング V2 の API が存在するかを返す。"""
        return True

    def generate_initial_noise(
        self, length: int, seed: int, offset: int
    ) -> NDArray[np.float32]:
        """シード値とオフセットから初期ノイズを生成する。同じシード値でオフセットを1増やすと、乱数列の開始位置が1フレーム進む。"""
        bit_generator = np.random.PCG64(seed % 2**32)
        bit_generator.advance(offset)
        generator = np.random.Generator(bit_generator)
        # NOTE: PCG64.advance の 1 ステップを 1 フレームに対応させるため、倍精度の一様乱数を生成してから float32 に変換する
        return generator.uniform(-1.0, 1.0, size=length).astype(np.float32)

    def predict_sing_consonant_length_forward(
        self,
        length: int,
        consonant: NDArray[np.int64],
        vowel: NDArray[np.int64],
        note_duration: NDArray[np.int64],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.int64]:
        """母音系列・子音系列・ノート列・スタイルIDから子音長系列を生成する"""
        result = []
        # mockとしての適当な処理、特に意味はない
        for i in range(length):
            # 子音が無い場合は長さ0
            if consonant[0, i] == -1:
                result.append(0)
                continue

            result.append(
                (
                    consonant[0, i] % 3
                    + vowel[0, i] % 5
                    + note_duration[0, i] % 7
                    + style_id % 11
                ).item()
            )
        return np.array(result, dtype=np.int64)

    def predict_sing_f0_forward(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """音素系列・ノート系列・スタイルIDから音高系列を生成する"""
        result = []
        # mockとしての適当な処理。大体MIDIノートに従う周波数になるように調整
        for i in range(length):
            if note[0, i] == -1:
                result.append(0)
                continue
            result.append(
                (
                    2 ** ((note[0, i] - 69) / 12)
                    * (440 + phoneme[0, i] / 10 + style_id)
                ).item()
            )
        return np.array(result, dtype=np.float32)

    def predict_sing_f0_forward_v2(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        initial_noise: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """音素系列・スタイルID・初期ノイズからフレームごとの楽譜の音高との差を生成する"""
        result = []
        for i in range(length):
            f0_ratio = (440 + phoneme[0, i] / 10 + style_id) / 440
            result.append((np.log(f0_ratio) + initial_noise[0, i] * 0.001).item())
        return np.array(result, dtype=np.float32)

    def predict_sing_volume_forward(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        f0: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """音素系列・ノート系列・音高系列・スタイルIDから音量系列を生成する"""
        result = []
        # mockとしての適当な処理。大体0~10の範囲になるように調整
        for i in range(length):
            if note[0, i] == -1:
                result.append(0)
                continue
            result.append(
                (
                    (phoneme[0, i] / 40)
                    * (note[0, i] / 88)
                    * (f0[0, i] / 440)
                    * ((1 / 2) ** style_id)
                    * 10
                ).item()
            )
        return np.array(result, dtype=np.float32)

    def predict_sing_volume_forward_v2(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        f0: NDArray[np.float32],
        tension: NDArray[np.float32],
        initial_noise: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """音素系列・ノート系列・音高系列・テンション系列・初期ノイズ・スタイルIDから音量系列を生成する"""
        volume = self.predict_sing_volume_forward(length, phoneme, note, f0, style_id)
        result = []
        for i in range(length):
            result.append(
                (volume[i] * np.exp(tension[0, i] + initial_noise[0, i] * 0.1)).item()
            )
        return np.array(result, dtype=np.float32)

    def sf_decode_forward(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        f0: NDArray[np.float32],
        volume: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """入力からダミー音声波形を生成する"""
        # 入力値を反映し、長さが 256 倍であるダミー配列を出力する
        result: list[float] = []
        for i in range(length):
            value = (
                _softsign(phoneme[0, i] / 40)
                + _softsign(f0[0, i] / 440)
                + _softsign(volume[0, i])
                + _softsign(style_id.item())
            ) / 4
            result += [value] * 256
        return np.array(result, dtype=np.float32)

    def sf_decode_forward_v2(
        self,
        length: int,
        phoneme: NDArray[np.int64],
        f0: NDArray[np.float32],
        volume: NDArray[np.float32],
        tension: NDArray[np.float32],
        style_id: NDArray[np.int64],
    ) -> NDArray[np.float32]:
        """入力からダミー音声波形を生成する"""
        # 入力値を反映し、長さが 512 倍であるダミー配列を出力する
        result: list[float] = []
        for i in range(length):
            value = (
                _softsign(phoneme[0, i] / 40)
                + _softsign(f0[0, i] / 440)
                + _softsign(volume[0, i])
                + _softsign(tension[0, i])
                + _softsign(style_id.item())
            ) / 5
            result += [value] * 512
        return np.array(result, dtype=np.float32)

    def supported_devices(self) -> str:
        """コアが対応するデバイスの情報をJSON文字列として取得する。"""
        return json.dumps({"cpu": True, "cuda": False, "dml": False})

    def finalize(self) -> None:
        """コアをファイナライズする。"""
        # 「コアのファイナライズが常に成功する」として扱う
        pass

    def load_model(self, style_id: int) -> None:
        """コアにモデルを読み込む。"""
        # 「モデルの読み込みが常に成功する」として扱う
        pass

    def is_model_loaded(self, style_id: int) -> bool:
        """コアに指定されたモデルが読み込まれているか確認する。"""
        # 「モデルが常に読み込まれている」として扱う
        return True

    def assert_core_success(self, result: bool) -> None:
        """コアの失敗を表すコードが現れた場合にそれを Python 例外へ変換する。"""
        # 「コアが常に成功する」として扱う
        pass
