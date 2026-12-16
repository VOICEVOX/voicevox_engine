"""全テスト共通の pytest 用 fixtures。"""

from random import Random

import pytest
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension

from voicevox_engine.tts_pipeline import song_engine


@pytest.fixture
def fixed_sing_phoneme_seeds(monkeypatch: pytest.MonkeyPatch) -> None:
    """歌唱クエリの生成時に音素へ割り当てるシードを固定する。"""
    # CPUによる音高の計算誤差でスナップショットの丸め結果が変わらないシードを使う。
    monkeypatch.setattr(song_engine, "sample", Random(15).sample)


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
