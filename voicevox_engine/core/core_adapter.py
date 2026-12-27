"""VOICEVOX CORE のアダプター"""

import json
import threading
from dataclasses import dataclass
from functools import cached_property
from itertools import chain
from typing import Literal, NewType

import numpy as np
from numpy.typing import NDArray
from pydantic import TypeAdapter

from ..metas.metas import StyleId
from .core_wrapper import CoreWrapper, OldCoreError

CoreStyleId = NewType("CoreStyleId", int)
CoreStyleType = Literal[
    "talk", "singing_teacher", "frame_decode", "sing", "streaming_talk"
]

_CoreStyleFeature = Literal["talk", "singing_teacher", "frame_decode", "streaming_talk"]


@dataclass(frozen=True)
class CoreCharacterStyle:
    """コアに含まれるキャラクターのスタイル情報"""

    name: str
    id: CoreStyleId
    type: CoreStyleType | None = "talk"


@dataclass(frozen=True)
class CoreCharacter:
    """コアに含まれるキャラクター情報"""

    name: str
    speaker_uuid: str
    styles: list[CoreCharacterStyle]
    version: str  # キャラクターのバージョン


_core_characters_adapter = TypeAdapter(list[CoreCharacter])


@dataclass(frozen=True)
class DeviceSupport:
    """音声ライブラリのデバイス利用可否"""

    cpu: bool
    cuda: bool  # CUDA (Nvidia GPU)
    dml: bool  # DirectML (Nvidia GPU/Radeon GPU等)


class CoreStyleIdError(Exception):
    """指定されたスタイルIDが利用できないエラー"""

    pass


class CoreAdapter:
    """
    コアのアダプター。

    ついでにコア内部で推論している処理をプロセスセーフにする。
    """

    def __init__(self, core: CoreWrapper):
        super().__init__()
        self.core = core
        self.mutex = threading.Lock()

    @property
    def default_sampling_rate(self) -> int:
        """デフォルトのサンプリングレート。"""
        return self.core.default_sampling_rate

    @property
    def song_v2_sampling_rate(self) -> int:
        """ソング V2 のサンプリングレート。"""
        return self.core.song_v2_sampling_rate

    @property
    def margin_width(self) -> int:
        """音声特徴量の前後に付加される無音部分のフレーム数。"""
        return self.core.audio_feature_margin_width

    @property
    def characters(self) -> list[CoreCharacter]:
        """キャラクター情報"""
        return _core_characters_adapter.validate_json(self.core.metas())

    @property
    def supported_devices(self) -> DeviceSupport | None:
        """デバイスサポート情報（None: 情報無し）"""
        try:
            supported_devices = json.loads(self.core.supported_devices())
            assert isinstance(supported_devices, dict)
            device_support = DeviceSupport(
                cpu=supported_devices["cpu"],
                cuda=supported_devices["cuda"],
                dml=supported_devices["dml"],
            )
        except OldCoreError:
            device_support = None
        return device_support

    @cached_property
    def _style_id_to_features(self) -> dict[StyleId, set[_CoreStyleFeature]]:
        """スタイル ID ごとの対応機能。"""
        style_id_to_features: dict[StyleId, set[_CoreStyleFeature]] = {}

        styles = map(lambda x: x.styles, self.characters)
        for style in chain.from_iterable(styles):
            style_type = style.type
            if style_type is None:
                style_type = "talk"

            core_style_features: set[_CoreStyleFeature]
            if style_type == "sing":
                core_style_features = {"frame_decode", "singing_teacher"}
            elif style_type == "streaming_talk":
                # NOTE: "streaming_talk"は"talk"を包含する
                core_style_features = {"streaming_talk", "talk"}
            else:
                core_style_features = {style_type}

            style_id = StyleId(style.id)
            style_features = style_id_to_features.get(style_id)
            if style_features is None:
                style_id_to_features[style_id] = core_style_features
            else:
                # NOTE: 同じスタイルが"frame_decode"と"singing_teacher"を持つ可能性がある
                style_features.update(core_style_features)

        return style_id_to_features

    def _assert_style_exists(self, style_id: StyleId) -> None:
        """指定されたスタイルが存在するか検証する。"""
        if style_id not in self._style_id_to_features:
            msg = "指定されたスタイルが見つかりませんでした。"
            raise CoreStyleIdError(msg)

    def _assert_style_supports_feature(
        self,
        style_id: StyleId,
        target_feature: _CoreStyleFeature,
    ) -> None:
        """指定されたスタイルが存在し、機能をサポートするか検証する。"""
        self._assert_style_exists(style_id)
        style_features = self._style_id_to_features[style_id]

        if target_feature not in style_features:
            msg = "指定されたスタイルはこの機能をサポートしていません。"
            raise CoreStyleIdError(msg)

    def is_song_v2_style(self, style_id: StyleId) -> bool:
        """指定されたスタイルがソング V2 かどうかを返す。"""
        # NOTE: ハミングも "frame_decode" を持つため、"singing_teacher" の有無で区別する
        # コアから VVM の世代を取得できないため、ソング V2 の API を持つコアで
        # 以前のソング用の VVM を使うと音高・音量・音声波形の生成に失敗する
        style_features = self._style_id_to_features.get(style_id)
        return (
            self.core.has_song_v2_api
            and style_features is not None
            and "singing_teacher" in style_features
        )

    def initialize_style_id_synthesis(
        self, style_id: StyleId, skip_reinit: bool
    ) -> None:
        """
        指定したスタイルでの音声合成を初期化する。

        何度も実行可能。未実装の場合は何もしない。

        Parameters
        ----------
        style_id : StyleId
            スタイルID
        skip_reinit : bool
            True の場合, 既に初期化済みのキャラクターの再初期化をスキップします
        """
        self._assert_style_exists(style_id)
        try:
            with self.mutex:
                # 以下の条件のいずれかを満たす場合, 初期化を実行する
                # 1. 引数 skip_reinit が False の場合
                # 2. キャラクターが初期化されていない場合
                if (not skip_reinit) or (not self.core.is_model_loaded(style_id)):
                    self.core.load_model(style_id)
        except OldCoreError:
            pass  # コアが古い場合はどうしようもないので何もしない

    def is_initialized_style_id_synthesis(self, style_id: StyleId) -> bool:
        """指定したスタイルでの音声合成が初期化されているかどうかを返す"""
        self._assert_style_exists(style_id)
        try:
            return self.core.is_model_loaded(style_id)
        except OldCoreError:
            return True  # コアが古い場合はどうしようもないのでTrueを返す

    def safe_yukarin_s_forward(
        self, phoneme_list_s: NDArray[np.int64], style_id: StyleId
    ) -> NDArray[np.float32]:
        """音素列から音素ごとの長さを求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「コア仕様に従う無音付加」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "talk")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        # 前後無音を付加する（詳細: voicevox_engine#924）
        phoneme_list_s = np.r_[0, phoneme_list_s, 0]

        with self.mutex:
            phoneme_length = self.core.yukarin_s_forward(
                length=len(phoneme_list_s),
                phoneme_list=phoneme_list_s,
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )

        # 前後無音に相当する領域を破棄する
        phoneme_length = phoneme_length[1:-1]

        return phoneme_length

    def safe_yukarin_sa_forward(
        self,
        vowel_phoneme_list: NDArray[np.int64],
        consonant_phoneme_list: NDArray[np.int64],
        start_accent_list: NDArray[np.int64],
        end_accent_list: NDArray[np.int64],
        start_accent_phrase_list: NDArray[np.int64],
        end_accent_phrase_list: NDArray[np.int64],
        style_id: StyleId,
    ) -> NDArray[np.float32]:
        """モーラごとの音素列とアクセント情報からモーラごとの音高を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「コア仕様に従う無音付加」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "talk")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        # 前後無音を付加する（詳細: voicevox_engine#924）
        vowel_phoneme_list = np.r_[0, vowel_phoneme_list, 0]
        consonant_phoneme_list = np.r_[-1, consonant_phoneme_list, -1]
        start_accent_list = np.r_[0, start_accent_list, 0]
        end_accent_list = np.r_[0, end_accent_list, 0]
        start_accent_phrase_list = np.r_[0, start_accent_phrase_list, 0]
        end_accent_phrase_list = np.r_[0, end_accent_phrase_list, 0]

        with self.mutex:
            f0_list: NDArray[np.float32] = self.core.yukarin_sa_forward(
                length=vowel_phoneme_list.shape[0],
                vowel_phoneme_list=vowel_phoneme_list[np.newaxis],
                consonant_phoneme_list=consonant_phoneme_list[np.newaxis],
                start_accent_list=start_accent_list[np.newaxis],
                end_accent_list=end_accent_list[np.newaxis],
                start_accent_phrase_list=start_accent_phrase_list[np.newaxis],
                end_accent_phrase_list=end_accent_phrase_list[np.newaxis],
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )[0]

        # 前後無音に相当する領域を破棄する
        f0_list = f0_list[1:-1]

        return f0_list

    def safe_decode_forward(
        self,
        phoneme: NDArray[np.float32],
        f0: NDArray[np.float32],
        style_id: StyleId,
    ) -> tuple[NDArray[np.float32], int]:
        """フレームごとの音素・音高とスタイル ID から波形を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "talk")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)
        with self.mutex:
            wave = self.core.decode_forward(
                length=phoneme.shape[0],
                phoneme_size=phoneme.shape[1],
                f0=f0[:, np.newaxis],
                phoneme=phoneme,
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )
        sr_wave = self.default_sampling_rate
        return wave, sr_wave

    def safe_generate_full_intermediate(
        self,
        phoneme: NDArray[np.float32],
        f0: NDArray[np.float32],
        style_id: StyleId,
    ) -> NDArray[np.float32]:
        """フレームごとの音素と音高から音声特徴量を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "streaming_talk")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)
        with self.mutex:
            audio_feature = self.core.generate_full_intermediate(
                length=phoneme.shape[0],
                phoneme_size=phoneme.shape[1],
                f0=f0[:, np.newaxis],
                phoneme=phoneme,
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )
        return audio_feature

    def safe_render_audio_segment(
        self,
        audio_feature: NDArray[np.float32],
        style_id: StyleId,
    ) -> tuple[NDArray[np.float32], int]:
        """音声特徴量とスタイル ID から音声波形を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "streaming_talk")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)
        with self.mutex:
            wave = self.core.render_audio_segment(
                length=audio_feature.shape[0],
                audio_feature=audio_feature,
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )
        sr_wave = self.default_sampling_rate
        return wave, sr_wave

    def generate_initial_noise(
        self, length: int, seed: int, offset: int
    ) -> NDArray[np.float32]:
        """シード値とオフセットから初期ノイズを生成する。"""
        return self.core.generate_initial_noise(length, seed, offset)

    def safe_predict_sing_consonant_length_forward(
        self,
        consonant: NDArray[np.int64],
        vowel: NDArray[np.int64],
        note_duration: NDArray[np.int64],
        style_id: StyleId,
    ) -> NDArray[np.int64]:
        """子音列・母音列・ノート長・スタイル ID から音素ごとの長さを求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「コア仕様に従う無音付加」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "singing_teacher")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        with self.mutex:
            consonant_length = self.core.predict_sing_consonant_length_forward(
                length=consonant.shape[0],
                consonant=consonant[np.newaxis],
                vowel=vowel[np.newaxis],
                note_duration=note_duration[np.newaxis],
                style_id=np.array(style_id, dtype=np.int64).reshape(-1),
            )

        return consonant_length

    def safe_predict_sing_f0_forward(
        self,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        initial_noise: NDArray[np.float32] | None,
        style_id: StyleId,
    ) -> NDArray[np.float32]:
        """フレームごとの音素・ノートとスタイル ID からフレームごとの音高を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「コア仕様に従う無音付加」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "singing_teacher")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        length = phoneme.shape[0]
        core_style_id = np.array(style_id, dtype=np.int64).reshape(-1)
        with self.mutex:
            if not self.is_song_v2_style(style_id):
                assert initial_noise is None
                return self.core.predict_sing_f0_forward(
                    length=length,
                    phoneme=phoneme[np.newaxis],
                    note=note[np.newaxis],
                    style_id=core_style_id,
                )

            assert initial_noise is not None
            log_f0_difference = self.core.predict_sing_f0_forward_v2(
                length=length,
                phoneme=phoneme[np.newaxis],
                note=note[np.newaxis],
                initial_noise=initial_noise[np.newaxis],
                style_id=core_style_id,
            )

        voiced_frames = np.flatnonzero(note != -1)
        if voiced_frames.size == 0:
            base_f0 = np.zeros(length, dtype=np.float32)
        else:
            voiced_f0 = 440.0 * 2.0 ** ((note[voiced_frames] - 69.0) / 12.0)
            base_f0 = np.interp(np.arange(length), voiced_frames, voiced_f0).astype(
                np.float32
            )

        # NOTE: CPU ごとの exp の丸め差を小さくするため、float64 で計算してから float32 に戻す
        f0: NDArray[np.float32] = (
            base_f0 * np.exp(log_f0_difference, dtype=np.float64)
        ).astype(np.float32)
        return f0

    def safe_predict_sing_volume_forward(
        self,
        phoneme: NDArray[np.int64],
        note: NDArray[np.int64],
        f0: NDArray[np.float32],
        tension: NDArray[np.float32] | None,
        initial_noise: NDArray[np.float32] | None,
        style_id: StyleId,
    ) -> NDArray[np.float32]:
        """フレームごとの音素・ノート・音高・テンションとスタイル ID からフレームごとの音量を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「コア仕様に従う無音付加」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "singing_teacher")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        length = phoneme.shape[0]
        core_style_id = np.array(style_id, dtype=np.int64).reshape(-1)
        with self.mutex:
            if not self.is_song_v2_style(style_id):
                assert tension is None
                assert initial_noise is None
                return self.core.predict_sing_volume_forward(
                    length=length,
                    phoneme=phoneme[np.newaxis],
                    note=note[np.newaxis],
                    f0=f0[np.newaxis],
                    style_id=core_style_id,
                )

            assert tension is not None
            assert initial_noise is not None
            return self.core.predict_sing_volume_forward_v2(
                length=length,
                phoneme=phoneme[np.newaxis],
                note=note[np.newaxis],
                f0=f0[np.newaxis],
                tension=tension[np.newaxis],
                initial_noise=initial_noise[np.newaxis],
                style_id=core_style_id,
            )

    def safe_sf_decode_forward(
        self,
        phoneme: NDArray[np.int64],
        f0: NDArray[np.float32],
        volume: NDArray[np.float32],
        tension: NDArray[np.float32] | None,
        style_id: StyleId,
    ) -> tuple[NDArray[np.float32], int]:
        """フレームごとの音素・音高・音量・テンションとスタイル ID から音声波形を求める。"""
        # 「指定スタイルを初期化」「mutexによる安全性」「系列長・データ型に関するアダプター」を提供する
        self._assert_style_supports_feature(style_id, "frame_decode")
        self.initialize_style_id_synthesis(style_id, skip_reinit=True)

        length = phoneme.shape[0]
        core_style_id = np.array(style_id, dtype=np.int64).reshape(-1)
        with self.mutex:
            if not self.is_song_v2_style(style_id):
                assert tension is None
                wave = self.core.sf_decode_forward(
                    length=length,
                    phoneme=phoneme[np.newaxis],
                    f0=f0[np.newaxis],
                    volume=volume[np.newaxis],
                    style_id=core_style_id,
                )
                return wave, self.default_sampling_rate

            assert tension is not None
            wave = self.core.sf_decode_forward_v2(
                length=length,
                phoneme=phoneme[np.newaxis],
                f0=f0[np.newaxis],
                volume=volume[np.newaxis],
                tension=tension[np.newaxis],
                style_id=core_style_id,
            )
            return wave, self.song_v2_sampling_rate
