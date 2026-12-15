"""/engine_manifest API のテスト。"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import hash_long_string
from voicevox_engine.app.application import generate_app
from voicevox_engine.dev.song_engine.mock import MockSongEngine
from voicevox_engine.tts_pipeline.song_engine import SongEngineManager
from voicevox_engine.utility.core_version_utility import MOCK_CORE_VERSION


def test_get_engine_manifest_200(
    client: TestClient, snapshot_json: SnapshotAssertion
) -> None:
    response = client.get("/engine_manifest")
    assert response.status_code == 200
    assert snapshot_json == hash_long_string(response.json())


@pytest.mark.usefixtures("without_sing_phoneme_seed")
def test_get_engine_manifest_without_sing_phoneme_seed(client: TestClient) -> None:
    response = client.get("/engine_manifest")
    assert response.status_code == 200
    assert response.json()["supported_features"]["sing_phoneme_seed"] is False


def test_get_engine_manifest_uses_mock_core_support_when_static_value_is_false(
    app_params: dict[str, Any],
) -> None:
    app_params["engine_manifest"].supported_features.sing_phoneme_seed = False
    song_engines = SongEngineManager()
    song_engines.register_engine(MockSongEngine(), MOCK_CORE_VERSION)
    app_params["song_engines"] = song_engines

    client = TestClient(generate_app(**app_params))
    response = client.get("/engine_manifest")

    assert response.status_code == 200
    assert response.json()["supported_features"]["sing_phoneme_seed"] is True
