"""/engine_manifest API のテスト。"""

import pytest
from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import hash_long_string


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
