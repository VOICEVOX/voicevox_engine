"""全テスト共通の pytest 用 fixtures。"""

from random import Random

import pytest
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension

from voicevox_engine.tts_pipeline import song_engine


@pytest.fixture
def fixed_sing_phoneme_seeds(monkeypatch: pytest.MonkeyPatch) -> None:
    """歌唱の音素に割り当てられるシードをテストごとに固定する。"""
    # CPUによる音高の計算誤差で丸め結果が変わらないシードを使う。
    rng = Random(15)
    monkeypatch.setattr(song_engine, "sample", rng.sample)
    monkeypatch.setattr(song_engine, "randint", rng.randint)


@pytest.fixture
def snapshot_json(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """
    syrupyでJSONをsnapshotするためのfixture。

    Examples
    --------
    >>> def test_foo(snapshot_json: SnapshotAssertion):
    >>>     assert snapshot_json == {"key": "value"}
    """
    return snapshot.use_extension(JSONSnapshotExtension)
