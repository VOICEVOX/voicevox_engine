"""歌声の音高補正"""

import numpy as np
from numpy.typing import NDArray

from .model import FramePhoneme
from .phoneme import Phoneme


def _tukey_window(length: int) -> NDArray[np.float64]:
    """ノートの両端で重みが小さくなるTukey窓を生成する"""
    if length < 2:
        return np.ones(length, dtype=np.float64)

    alpha = 0.5
    frames = np.arange(length)
    distance = np.minimum(frames, frames[::-1])
    phase = np.minimum(2 * distance / (alpha * (length - 1)), 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * phase)


def _calc_note_pitch_correction(
    pitch_difference: NDArray[np.float64],
    voiced: NDArray[np.bool_],
    vowel_length: int,
) -> float:
    """母音の音高と楽譜の音高の差からノートの補正量を半音単位で求める"""
    # ノートの中央に近く、楽譜の音高に近い母音を重くする
    weights = _tukey_window(len(pitch_difference)) * voiced
    weights[: len(pitch_difference) - vowel_length] = 0
    weights *= np.exp(-0.5 * (pitch_difference / 0.5) ** 2)

    # 音高が急に変化するフレームの重みを小さくする
    if len(pitch_difference) >= 5:
        # NOTE: 5点を3次式で近似した残差は、4階差分の係数 [1, -4, 6, -4, 1] への射影で求まる
        # 係数の二乗和は70で、両端の2フレームずつは最初と最後の5点から求める
        diff = np.diff(pitch_difference, n=4) / 70
        residual = np.r_[diff[0], -4 * diff[0], 6 * diff, -4 * diff[-1], diff[-1]]
        weights /= np.minimum(1 + 27 * np.abs(residual), 15)

    if weights.sum() == 0:
        return 0.0
    return -np.average(pitch_difference, weights=weights).item()


def _smooth_pitch_correction(
    correction: NDArray[np.float64],
) -> NDArray[np.float64]:
    """ノートごとの音高の補正量をガウス窓で滑らかにつなぐ"""
    FRAMERATE = 93.75  # 48000 / 512 [frame/sec]
    sigma = 0.030 * FRAMERATE
    radius = round(4 * sigma)
    frames = np.arange(-radius, radius + 1)
    window = np.exp(-0.5 * (frames / sigma) ** 2)
    padded = np.pad(correction, radius, mode="symmetric")
    return np.convolve(padded, window / window.sum(), mode="valid")


def smooth_pitch(f0: NDArray[np.float32]) -> NDArray[np.float32]:
    """歌声の音高を5フレームのBlackman窓で滑らかにする"""
    if len(f0) == 0:
        return f0

    window = np.blackman(5).astype(np.float32)
    padded = np.pad(f0, len(window) // 2, mode="constant")
    return np.convolve(padded, window / window.sum(), mode="valid")


def correct_pitch(
    f0: NDArray[np.float32],
    phonemes: list[FramePhoneme],
    frame_keys: NDArray[np.int64],
) -> NDArray[np.float32]:
    """ノートごとに歌声の音高を楽譜の音高に合わせて補正する"""
    voiced = (frame_keys >= 0) & (f0 > 0)
    if not np.any(voiced):
        return f0

    # フレームごとの音高をノート番号に変換する
    note_numbers = np.zeros(len(f0), dtype=np.float64)
    note_numbers[voiced] = 69.0 + 12.0 * np.log2(f0[voiced].astype(np.float64) / 440.0)
    pitch_difference = note_numbers - frame_keys

    # 1ノートに1モーラなので、モーラの末尾でノートを区切る
    correction = np.zeros(len(f0), dtype=np.float64)
    start = 0
    end = 0
    for phoneme in phonemes:
        end += phoneme.frame_length
        if not Phoneme(phoneme.phoneme).is_mora_tail():
            continue

        if phoneme.phoneme not in ("pau", "cl"):
            correction[start:end] = _calc_note_pitch_correction(
                pitch_difference[start:end], voiced[start:end], phoneme.frame_length
            )
        start = end

    correction = _smooth_pitch_correction(correction)
    corrected_f0 = f0.copy()
    corrected_f0[voiced] *= 2.0 ** (correction[voiced] / 12.0)
    return corrected_f0
