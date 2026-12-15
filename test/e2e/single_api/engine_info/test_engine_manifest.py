"""/engine_manifest API のテスト。"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import hash_long_string
from voicevox_engine.app.application import generate_app


def test_get_engine_manifest_200(
    client: TestClient, snapshot_json: SnapshotAssertion
) -> None:
    response = client.get("/engine_manifest")
    assert response.status_code == 200
    assert snapshot_json == hash_long_string(response.json())


@pytest.mark.usefixtures("without_sing_phoneme_seed")
def test_get_engine_manifest_uses_static_value_without_core_seed_support(
    client: TestClient,
) -> None:
    response = client.get("/engine_manifest")
    assert response.status_code == 200
    assert response.json()["supported_features"]["sing_phoneme_seed"] is True


def test_get_engine_manifest_uses_static_false_with_core_seed_support(
    app_params: dict[str, Any],
) -> None:
    app_params["engine_manifest"].supported_features.sing_phoneme_seed = False

    client = TestClient(generate_app(**app_params))
    response = client.get("/engine_manifest")

    assert response.status_code == 200
    assert response.json()["supported_features"]["sing_phoneme_seed"] is False
