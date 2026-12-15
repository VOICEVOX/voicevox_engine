"""全テスト共通の pytest 用 fixtures。"""

import pytest
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension

from voicevox_engine.dev.core.mock import MockCoreWrapper


@pytest.fixture
def without_sing_phoneme_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    """歌唱のシードに対応していないコアを模擬する。"""
    monkeypatch.setattr(MockCoreWrapper, "has_singing_teacher_v2_api", False)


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
