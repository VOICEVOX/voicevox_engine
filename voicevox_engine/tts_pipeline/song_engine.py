"""歌声音声合成エンジン"""

import warnings
from collections import Counter
from random import randint, sample
from typing import Any, Final, Literal

import numpy as np
from numpy.typing import NDArray

from ..core.core_adapter import CoreAdapter, DeviceSupport
from ..core.core_initializer import CoreManager
from ..core.core_wrapper import CoreWrapper
from ..metas.metas import StyleId
from ..utility.core_version_utility import MOCK_CORE_VERSION, get_latest_version
from .audio_postprocessing import raw_wave_to_output_wave
from .model import (
    FrameAudioQuery,
    FramePhoneme,
    Note,
    NoteId,
    Score,
    Seeding,
)
from .mora_mapping import mora_kana_to_mora_phonemes
from .phoneme import Phoneme
from .pitch_correction import correct_pitch, smooth_pitch


class SongInvalidInputError(Exception):
    """Sing の不正な入力エラー"""

    pass


def _to_tension_array(tensions: list[float] | None, length: int) -> NDArray[np.float32]:
    """フレームごとのテンションをnumpy配列に変換する"""
    if tensions is None:
        return np.zeros(length, dtype=np.float32)
    return np.array(tensions, dtype=np.float32)


def _frame_query_to_sf_decoder_feature(
    query: FrameAudioQuery,
    is_song_v2_style: bool,
) -> tuple[
    NDArray[np.int64],
    NDArray[np.float32],
    NDArray[np.float32],
    NDArray[np.float32] | None,
]:
    """歌声合成用のクエリからフレームごとの音素・音高・音量・テンションを得る"""
    # 各データを分解・numpy配列に変換する
    phonemes = []
    phoneme_lengths = []

    for phoneme in query.phonemes:
        if phoneme.phoneme not in Phoneme._PHONEME_LIST:
            msg = f"phoneme {phoneme.phoneme} is not valid"
            raise SongInvalidInputError(msg)

        phonemes.append(Phoneme(phoneme.phoneme).id)
        phoneme_lengths.append(phoneme.frame_length)

    phonemes_array = np.array(phonemes, dtype=np.int64)
    phoneme_lengths_array = np.array(phoneme_lengths, dtype=np.int64)

    frame_phonemes = np.repeat(phonemes_array, phoneme_lengths_array)
    f0s = np.array(query.f0, dtype=np.float32)
    volumes = np.array(query.volume, dtype=np.float32)
    tensions = (
        _to_tension_array(query.tension, len(frame_phonemes))
        if is_song_v2_style
        else None
    )

    return frame_phonemes, f0s, volumes, tensions


def _notes_to_keys_and_phonemes(
    notes: list[Note],
) -> tuple[
    NDArray[np.int64],
    NDArray[np.int64],
    NDArray[np.int64],
    NDArray[np.int64],
    NDArray[np.int64],
    list[NoteId | None],
]:
    """
    ノート単位の長さ・モーラ情報や、音素列・音素ごとのキー列を作成する

    Parameters
    ----------
    notes : list[Note]
        ノート列

    Returns
    -------
    note_lengths : NDArray[np.int64]
        ノートの長さ列
    note_consonants : NDArray[np.int64]
        ノートの子音ID列
    note_vowels : NDArray[np.int64]
        ノートの母音ID列
    phonemes : NDArray[np.int64]
        音素列
    phoneme_keys : NDArray[np.int64]
        音素ごとのキー列
    phoneme_note_ids : list[NoteId]
        音素ごとのノートID列
    """
    note_lengths: list[int] = []
    note_consonants: list[int] = []
    note_vowels: list[int] = []
    phonemes: list[int] = []
    phoneme_keys: list[int] = []
    phoneme_note_ids: list[NoteId | None] = []

    for note in notes:
        if note.lyric == "":
            if note.key is not None:
                msg = "lyricが空文字列の場合、keyはnullである必要があります。"
                raise SongInvalidInputError(msg)
            note_lengths.append(note.frame_length)
            note_consonants.append(-1)
            note_vowels.append(0)  # pau
            phonemes.append(0)  # pau
            phoneme_keys.append(-1)
            phoneme_note_ids.append(note.id)
        else:
            if note.key is None:
                msg = "keyがnullの場合、lyricは空文字列である必要があります。"
                raise SongInvalidInputError(msg)

            # TODO: 1ノートに複数のモーラがある場合の処理
            mora_phonemes = mora_kana_to_mora_phonemes.get(
                note.lyric  # type: ignore
            ) or mora_kana_to_mora_phonemes.get(
                _hira_to_kana(note.lyric)  # type: ignore
            )
            if mora_phonemes is None:
                msg = f"lyricが不正です: {note.lyric}"
                raise SongInvalidInputError(msg)

            consonant, vowel = mora_phonemes
            if consonant is None:
                consonant_id = -1
            else:
                consonant_id = Phoneme(consonant).id
            vowel_id = Phoneme(vowel).id

            note_lengths.append(note.frame_length)
            note_consonants.append(consonant_id)
            note_vowels.append(vowel_id)
            if consonant_id != -1:
                phonemes.append(consonant_id)
                phoneme_keys.append(note.key)
                phoneme_note_ids.append(note.id)
            phonemes.append(vowel_id)
            phoneme_keys.append(note.key)
            phoneme_note_ids.append(note.id)

    # 各データをnumpy配列に変換する
    note_lengths_array = np.array(note_lengths, dtype=np.int64)
    note_consonants_array = np.array(note_consonants, dtype=np.int64)
    note_vowels_array = np.array(note_vowels, dtype=np.int64)
    phonemes_array = np.array(phonemes, dtype=np.int64)
    phoneme_keys_array = np.array(phoneme_keys, dtype=np.int64)

    return (
        note_lengths_array,
        note_consonants_array,
        note_vowels_array,
        phonemes_array,
        phoneme_keys_array,
        phoneme_note_ids,
    )


def _hira_to_kana(text: str) -> str:
    """ひらがなをカタカナに変換する"""
    return "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゔ" else c for c in text)


def _calc_phoneme_lengths(
    consonant_lengths: NDArray[np.int64],
    note_durations: NDArray[np.int64],
) -> NDArray[np.int64]:
    """
    子音長と音符長から音素長を計算する。

    母音はノートの頭にくるようにするため、予測された子音長は前のノートの長さを超えないように調整される。
    """
    phoneme_durations = []
    for i in range(len(consonant_lengths)):
        if i < len(consonant_lengths) - 1:
            # 最初のノートは子音長が0の、pauである必要がある
            if i == 0 and consonant_lengths[i] != 0:
                msg = f"consonant_lengths[0] must be 0, but {consonant_lengths[0]}"
                raise SongInvalidInputError(msg)

            next_consonant_length = consonant_lengths[i + 1]
            note_duration = note_durations[i]

            # もし、次のノートの子音長が負になる場合、現在のノートの半分にする
            # NOTE: 将来的にコアは非負になるのでこの処理は不要になる
            if next_consonant_length < 0:
                next_consonant_length = consonant_lengths[i + 1] = note_duration // 2
            vowel_length = note_duration - next_consonant_length

            # もし、現在のノートの母音長が負になる場合、
            # 次のノートの子音長を現在のノートの半分にする
            if vowel_length < 0:
                next_consonant_length = consonant_lengths[i + 1] = note_duration // 2
                vowel_length = note_duration - next_consonant_length

            phoneme_durations.append(vowel_length)
            if next_consonant_length > 0:
                phoneme_durations.append(next_consonant_length)
        else:
            vowel_length = note_durations[i]
            phoneme_durations.append(vowel_length)

    phoneme_durations_array = np.array(phoneme_durations, dtype=np.int64)
    return phoneme_durations_array


def _notes_and_phonemes_to_frame_features(
    notes: list[Note], phonemes: list[FramePhoneme]
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """ノート列と歌声合成用の音素からフレームごとの音素 ID とキーを得る"""
    _, _, _, phonemes_from_notes, phoneme_keys, _ = _notes_to_keys_and_phonemes(notes)
    phonemes_array = np.array([Phoneme(p.phoneme).id for p in phonemes], dtype=np.int64)
    phoneme_lengths = np.array([p.frame_length for p in phonemes], dtype=np.int64)

    # notesから生成した音素系列と、FrameAudioQueryが持つ音素系列が一致しているか確認
    # この確認によって、phoneme_keysが使用可能かを間接的に確認する
    if not np.array_equal(phonemes_array, phonemes_from_notes):
        msg = (
            "Scoreから抽出した音素列とFrameAudioQueryから抽出した音素列が一致しません。"
        )
        raise SongInvalidInputError(msg)

    frame_phonemes = np.repeat(phonemes_array, phoneme_lengths)
    frame_keys = np.repeat(phoneme_keys, phoneme_lengths)
    return frame_phonemes, frame_keys


def _warn_duplicate_seeds(phonemes: list[FramePhoneme]) -> None:
    """重複する音素シードがある場合に警告する"""
    seed_counts = Counter(p.seeding.seed for p in phonemes if p.seeding is not None)
    duplicate_seeds = sorted(seed for seed, count in seed_counts.items() if count > 1)
    if len(duplicate_seeds) != 0:
        msg = f"同じ歌唱音声合成用のクエリ内で指定されたシード値が重複しています。シード値は {duplicate_seeds} です。"
        warnings.warn(msg, stacklevel=1)


def _sample_phoneme_seeds(count: int) -> list[int]:
    """音素に割り当てるシードを候補から重複なく選ぶ"""
    return sample(range(-(2**31), 2**31), count)


class SongEngine:
    """音声合成器（core）の管理/実行/プロキシと音声合成フロー"""

    def __init__(self, core: CoreWrapper):
        super().__init__()
        self._core = CoreAdapter(core)

    def get_default_sampling_rate(self, style_id: StyleId) -> int:
        """サンプリングレートの初期値を取得する。"""
        if not self._core.is_song_v2_style(style_id):
            return self._core.default_sampling_rate
        return self._core.song_v2_sampling_rate

    @property
    def supported_devices(self) -> DeviceSupport | None:
        """合成時に各デバイスが利用可能か否かの一覧を取得する。"""
        return self._core.supported_devices

    def _generate_initial_noise(
        self, phonemes: list[FramePhoneme]
    ) -> NDArray[np.float32]:
        """音素ごとのシード設定からフレームごとの初期ノイズを生成する"""
        noise = np.zeros(
            sum(phoneme.frame_length for phoneme in phonemes), dtype=np.float32
        )
        start = 0
        for phoneme in phonemes:
            seeding = phoneme.seeding
            if seeding is None:
                seeding = Seeding(seed=randint(-(2**31), 2**31 - 1), offset=0)

            end = start + phoneme.frame_length
            noise[start:end] = self._core.generate_initial_noise(
                phoneme.frame_length, seeding.seed, seeding.offset
            )
            start = end
        return noise

    def create_phoneme_and_f0_and_tension_and_volume(
        self,
        score: Score,
        style_id: StyleId,
    ) -> tuple[list[FramePhoneme], list[float], list[float] | None, list[float]]:
        """歌声合成用の楽譜・スタイルIDに基づいてフレームごとの音素・音高・テンション・音量を生成する"""
        notes = score.notes

        if len(notes) > 0 and notes[0].lyric != "":
            msg = "先頭のノートは休符（lyricが空文字列）である必要があります。"
            raise SongInvalidInputError(msg)

        (
            note_lengths_array,
            note_consonants_array,
            note_vowels_array,
            phonemes_array,
            phoneme_keys_array,
            phoneme_note_ids,
        ) = _notes_to_keys_and_phonemes(notes)

        # コアを用いて子音長を生成する
        consonant_lengths = self._core.safe_predict_sing_consonant_length_forward(
            note_consonants_array, note_vowels_array, note_lengths_array, style_id
        )

        # 予測した子音長を元に、すべての音素長を計算する
        phoneme_lengths = _calc_phoneme_lengths(consonant_lengths, note_lengths_array)

        # 時間スケールを変更する（音素 → フレーム）
        frame_phonemes = np.repeat(phonemes_array, phoneme_lengths)
        frame_keys = np.repeat(phoneme_keys_array, phoneme_lengths)

        is_song_v2_style = self._core.is_song_v2_style(style_id)
        seedings: list[Seeding | None] = (
            [
                Seeding(seed=seed, offset=0)
                for seed in _sample_phoneme_seeds(len(phonemes_array))
            ]
            if is_song_v2_style
            else [None] * len(phonemes_array)
        )
        phoneme_data_list = [
            FramePhoneme(
                phoneme=Phoneme._PHONEME_LIST[phoneme_id],
                frame_length=phoneme_duration,
                note_id=phoneme_note_id,
                seeding=seeding,
            )
            for phoneme_id, phoneme_duration, phoneme_note_id, seeding in zip(
                phonemes_array, phoneme_lengths, phoneme_note_ids, seedings, strict=True
            )
        ]
        initial_noise = (
            self._generate_initial_noise(phoneme_data_list)
            if is_song_v2_style
            else None
        )

        # コアを用いて音高を生成する
        f0s = self._core.safe_predict_sing_f0_forward(
            frame_phonemes, frame_keys, initial_noise, style_id
        )
        if is_song_v2_style:
            f0s = smooth_pitch(f0s)
            f0s = correct_pitch(f0s, phoneme_data_list, frame_keys)

        tensions = (
            np.zeros(len(frame_phonemes), dtype=np.float32)
            if is_song_v2_style
            else None
        )

        # コアを用いて音量を生成する
        # FIXME: 変数名のsいらない？
        volumes = self._core.safe_predict_sing_volume_forward(
            frame_phonemes, frame_keys, f0s, tensions, initial_noise, style_id
        )

        # mypyの型チェックを通すために明示的に型を付ける
        f0_list: list[float] = f0s.tolist()
        tension_list: list[float] | None = (
            tensions.tolist() if tensions is not None else None
        )
        volume_list: list[float] = volumes.tolist()

        return phoneme_data_list, f0_list, tension_list, volume_list

    def create_f0_from_phoneme(
        self,
        score: Score,
        phonemes: list[FramePhoneme],
        style_id: StyleId,
    ) -> list[float]:
        """歌声合成用の音素・スタイルIDに基づいて基本周波数を生成する"""
        frame_phonemes, frame_keys = _notes_and_phonemes_to_frame_features(
            score.notes, phonemes
        )
        _warn_duplicate_seeds(phonemes)
        is_song_v2_style = self._core.is_song_v2_style(style_id)
        initial_noise = (
            self._generate_initial_noise(phonemes) if is_song_v2_style else None
        )

        # コアを用いて音高を生成する
        f0s = self._core.safe_predict_sing_f0_forward(
            frame_phonemes, frame_keys, initial_noise, style_id
        )
        if is_song_v2_style:
            f0s = smooth_pitch(f0s)
            f0s = correct_pitch(f0s, phonemes, frame_keys)

        # mypyの型チェックを通すために明示的に型を付ける
        f0_list: list[float] = f0s.tolist()

        return f0_list

    def create_volume_from_phoneme_and_f0_and_tension(
        self,
        score: Score,
        phonemes: list[FramePhoneme],
        f0s: list[float],
        tensions: list[float] | None,
        style_id: StyleId,
    ) -> list[float]:
        """歌声合成用の音素・音高・テンション・スタイルIDに基づいて音量を生成する"""
        frame_phonemes, frame_keys = _notes_and_phonemes_to_frame_features(
            score.notes, phonemes
        )
        f0_array = np.array(f0s, dtype=np.float32)

        _warn_duplicate_seeds(phonemes)
        is_song_v2_style = self._core.is_song_v2_style(style_id)
        tension_array = (
            _to_tension_array(tensions, len(frame_phonemes))
            if is_song_v2_style
            else None
        )
        initial_noise = (
            self._generate_initial_noise(phonemes) if is_song_v2_style else None
        )

        # コアを用いて音量を生成する
        volumes = self._core.safe_predict_sing_volume_forward(
            frame_phonemes, frame_keys, f0_array, tension_array, initial_noise, style_id
        )

        # mypyの型チェックを通すために明示的に型を付ける
        volume_list: list[float] = volumes.tolist()

        return volume_list

    def frame_synthesize_wave(
        self,
        query: FrameAudioQuery,
        style_id: StyleId,
    ) -> NDArray[np.float32]:
        """歌声合成用のクエリ・スタイルIDに基づいて音声波形を生成する"""
        phoneme, f0, volume, tension = _frame_query_to_sf_decoder_feature(
            query, self._core.is_song_v2_style(style_id)
        )
        raw_wave, sr_raw_wave = self._core.safe_sf_decode_forward(
            phoneme, f0, volume, tension, style_id
        )
        wave = raw_wave_to_output_wave(query, raw_wave, sr_raw_wave)
        return wave


class SongEngineNotFound(Exception):
    """SongEngine が見つからないエラー"""

    def __init__(self, *args: list[Any], version: str, **kwargs: dict[str, Any]):
        """SongEngine のバージョン番号を用いてインスタンス化する。"""
        super().__init__(*args, **kwargs)
        self.version = version


class MockSongEngineNotFound(Exception):
    """モック SongEngine が見つからないエラー"""


type LatestVersion = Literal["LATEST_VERSION"]
LATEST_VERSION: Final[LatestVersion] = "LATEST_VERSION"


class SongEngineManager:
    """Song エンジンの集まりを一括管理するマネージャー"""

    def __init__(self) -> None:
        self._engines: dict[str, SongEngine] = {}

    def versions(self) -> list[str]:
        """登録されたエンジンのバージョン一覧を取得する。"""
        return list(self._engines.keys())

    def _latest_version(self) -> str:
        return get_latest_version(self.versions())

    def register_engine(self, engine: SongEngine, version: str) -> None:
        """エンジンを登録する。"""
        self._engines[version] = engine

    def get_song_engine(self, version: str | LatestVersion) -> SongEngine:
        """指定バージョンのエンジンを取得する。"""
        if version == LATEST_VERSION:
            return self._engines[self._latest_version()]
        elif version in self._engines:
            return self._engines[version]
        elif version == MOCK_CORE_VERSION:
            raise MockSongEngineNotFound()
        else:
            raise SongEngineNotFound(version=version)


def make_song_engines_from_cores(core_manager: CoreManager) -> SongEngineManager:
    """コア一覧からSongエンジン一覧を生成する"""
    song_engines = SongEngineManager()
    for ver, core in core_manager.items():
        if ver == MOCK_CORE_VERSION:
            from ..dev.song_engine.mock import MockSongEngine

            song_engines.register_engine(MockSongEngine(), ver)
        else:
            song_engines.register_engine(SongEngine(core.core), ver)
    return song_engines
