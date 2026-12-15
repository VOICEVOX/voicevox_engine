"""CoreWrapper のテスト。"""

from ctypes import POINTER, _Pointer, c_bool, c_float, c_int32, c_int64, c_size_t
from unittest.mock import Mock

import numpy as np
import pytest

from voicevox_engine.core.core_wrapper import (
    CoreError,
    CoreWrapper,
    _check_and_type_apis,
)

_SING_PHONEME_SEED_APIS = (
    "generate_initial_noise",
    "predict_sing_f0_forward_v2",
    "predict_sing_volume_forward_v2",
)


def _mock_core_apis(*names: str) -> tuple[CoreWrapper, Mock]:
    core = CoreWrapper.__new__(CoreWrapper)
    apis = Mock(spec=list(names))
    core.core = apis
    core.api_exists = _check_and_type_apis(core.core)
    return core, apis


@pytest.mark.parametrize("missing_api", _SING_PHONEME_SEED_APIS)
def test_rejects_incompatible_singing_apis(missing_api: str) -> None:
    core, apis = _mock_core_apis(
        "predict_sing_f0_forward",
        "predict_sing_volume_forward",
        *(name for name in _SING_PHONEME_SEED_APIS if name != missing_api),
    )
    frames_int = np.zeros((1, 1), dtype=np.int64)
    frames_float = np.zeros((1, 1), dtype=np.float32)
    style_id = np.array([7], dtype=np.int64)

    assert not core.supports_sing_phoneme_seed
    with pytest.raises(
        CoreError, match="従来の歌唱用音高・音量の推論に対応していません"
    ):
        core.predict_sing_f0_forward(1, frames_int, frames_int, style_id)
    with pytest.raises(
        CoreError, match="従来の歌唱用音高・音量の推論に対応していません"
    ):
        core.predict_sing_volume_forward(
            1, frames_int, frames_int, frames_float, style_id
        )
    apis.predict_sing_f0_forward.assert_not_called()
    apis.predict_sing_volume_forward.assert_not_called()


def test_generate_initial_noise_uses_signed_seed_and_offset() -> None:
    core, apis = _mock_core_apis(*_SING_PHONEME_SEED_APIS)

    def generate_initial_noise(
        length: c_size_t, seed: c_int32, offset: c_int32, output: _Pointer[c_float]
    ) -> None:
        assert (length.value, seed.value, offset.value) == (2, -(2**31), -1)
        output[0] = 0.25
        output[1] = -0.5

    apis.generate_initial_noise.side_effect = generate_initial_noise

    assert core.supports_sing_phoneme_seed
    assert apis.generate_initial_noise.argtypes == (
        c_size_t,
        c_int32,
        c_int32,
        POINTER(c_float),
    )
    assert apis.generate_initial_noise.restype is None
    assert core.generate_initial_noise(2, -(2**31), -1).tolist() == [0.25, -0.5]


def test_predict_sing_volume_forward_v2_passes_inputs_and_propagates_core_error() -> (
    None
):
    core, apis = _mock_core_apis(*_SING_PHONEME_SEED_APIS, "last_error_message")
    phoneme = np.array([[7]], dtype=np.int64)
    note = np.array([[60]], dtype=np.int64)
    f0 = np.array([[260.0]], dtype=np.float32)
    tension = np.array([[0.0]], dtype=np.float32)
    noise = np.array([[-0.5]], dtype=np.float32)
    style_id = np.array([9], dtype=np.int64)
    apis.predict_sing_volume_forward_v2.return_value = False
    apis.last_error_message.return_value = (
        "歌唱モデルが音量の推論に対応していません。".encode()
    )

    with pytest.raises(CoreError, match="歌唱モデルが音量の推論に対応していません"):
        core.predict_sing_volume_forward_v2(
            1, phoneme, note, f0, tension, noise, style_id
        )

    assert apis.predict_sing_volume_forward_v2.argtypes == (
        c_int64,
        POINTER(c_int64),
        POINTER(c_int64),
        POINTER(c_float),
        POINTER(c_float),
        POINTER(c_float),
        POINTER(c_int64),
        POINTER(c_float),
    )
    assert apis.predict_sing_volume_forward_v2.restype is c_bool
    length, *pointers, _ = apis.predict_sing_volume_forward_v2.call_args.args
    assert length.value == 1
    assert [pointer[0] for pointer in pointers] == [7, 60, 260.0, 0.0, -0.5, 9]


def test_sing_forward_v2_rejects_short_inputs() -> None:
    core, apis = _mock_core_apis(*_SING_PHONEME_SEED_APIS)
    frames_int = np.zeros((1, 2), dtype=np.int64)
    frames_float = np.zeros((1, 2), dtype=np.float32)
    style_id = np.array([7], dtype=np.int64)

    with pytest.raises(
        ValueError, match="歌唱推論に必要な入力の要素数が不足しています"
    ):
        core.predict_sing_f0_forward_v2(
            2, frames_int, frames_int, frames_float[:, :1], style_id
        )
    with pytest.raises(
        ValueError, match="歌唱推論に必要な入力の要素数が不足しています"
    ):
        core.predict_sing_volume_forward_v2(
            2,
            frames_int,
            frames_int,
            frames_float[:, :1],
            frames_float,
            frames_float,
            style_id,
        )
    apis.predict_sing_f0_forward_v2.assert_not_called()
    apis.predict_sing_volume_forward_v2.assert_not_called()
