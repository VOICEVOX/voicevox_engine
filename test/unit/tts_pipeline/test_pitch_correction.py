"""correct_pitch 関数の単体テスト。"""

import numpy as np

from voicevox_engine.tts_pipeline.model import FramePhoneme
from voicevox_engine.tts_pipeline.pitch_correction import correct_pitch


def test_correct_pitch() -> None:
    """母音から求めた補正量でノート全体の音高を補正する"""
    # Inputs
    f0 = np.array([441.0, 441.0, 450.0, 450.0, 450.0, 450.0], dtype=np.float32)
    phonemes = [
        FramePhoneme(phoneme="k", frame_length=2),
        FramePhoneme(phoneme="a", frame_length=4),
    ]
    frame_keys = np.full(6, 69, dtype=np.int64)
    # Expects
    true_f0 = f0 * (440.0 / 450.0)
    # Outputs
    corrected_f0 = correct_pitch(f0, phonemes, frame_keys)

    # Test
    assert np.allclose(corrected_f0, true_f0)
