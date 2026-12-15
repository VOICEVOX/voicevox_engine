"""CoreWrapper のテスト。"""

import numpy as np
import pytest

from voicevox_engine.dev.core.mock import MockCoreWrapper


@pytest.mark.parametrize("offset", [-(2**31), -2, 2**31 - 4])
def test_mock_generate_initial_noise_selects_a_sequence_slice(offset: int) -> None:
    core = MockCoreWrapper()
    noise = core.generate_initial_noise(5, -11, offset)
    shifted_noise = core.generate_initial_noise(2, -11, offset + 3)

    np.testing.assert_array_equal(shifted_noise, noise[3:])
