"""歌唱のテスト。"""

from typing import Any
from unittest.mock import Mock, call, patch

import pytest
from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import hash_wave_floats_from_wav_bytes
from voicevox_engine.dev.core.mock import MockCoreWrapper


@pytest.mark.usefixtures("without_sing_phoneme_seed")
def test_楽譜とキャラクターIDから音声を合成できる(
    client: TestClient, snapshot: SnapshotAssertion
) -> None:
    # 楽譜とキャラクター ID から FrameAudioQuery を生成する
    score = {
        "notes": [
            {"key": None, "frame_length": 10, "lyric": ""},
            {"key": 30, "frame_length": 3, "lyric": "て"},
            {"key": 30, "frame_length": 3, "lyric": "す"},
            {"key": 40, "frame_length": 1, "lyric": "と"},
            {"key": None, "frame_length": 10, "lyric": ""},
        ]
    }
    frame_audio_query_res = client.post(
        "/sing_frame_audio_query", params={"speaker": 7}, json=score
    )
    frame_audio_query = frame_audio_query_res.json()

    # FrameAudioQuery から音声波形を生成する
    frame_synthesis_res = client.post(
        "/frame_synthesis", params={"speaker": 7}, json=frame_audio_query
    )

    # リクエストが成功している
    assert frame_synthesis_res.status_code == 200

    # FileResponse 内の .wav から抽出された音声波形が一致する
    assert frame_synthesis_res.headers["content-type"] == "audio/wav"
    assert snapshot == hash_wave_floats_from_wav_bytes(frame_synthesis_res.read())


def _seeded_sing_request() -> dict[str, Any]:
    return {
        "score": {
            "notes": [
                {"key": None, "frame_length": 2, "lyric": ""},
                {"key": 60, "frame_length": 3, "lyric": "あ"},
                {"key": 62, "frame_length": 3, "lyric": "い"},
            ]
        },
        "frame_audio_query": {
            "phonemes": [
                {"phoneme": "pau", "frame_length": 2, "seeding": {"seed": -10}},
                {"phoneme": "a", "frame_length": 3, "seeding": {"seed": -11}},
                {"phoneme": "i", "frame_length": 3, "seeding": {"seed": -12}},
            ],
            "f0": [0.0] * 2 + [260.0] * 3 + [290.0] * 3,
            "volume": [0.0] * 8,
            "volumeScale": 1.0,
            "outputSamplingRate": 24000,
            "outputStereo": False,
        },
    }


def test_歌唱クエリのシードを再送すると音高と音量を再現できる(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    body = _seeded_sing_request()
    response = client.post(
        "/sing_frame_audio_query", params={"speaker": 9}, json=body["score"]
    )
    assert response.status_code == 200
    query = response.json()
    assert "同じ楽譜内で指定されたシード値が重複しています。" not in caplog.text

    seedings = [phoneme["seeding"] for phoneme in query["phonemes"]]
    assert all(-(2**31) <= seeding["seed"] < 2**31 for seeding in seedings)
    assert all(seeding["offset"] == 0 for seeding in seedings)
    assert len({seeding["seed"] for seeding in seedings}) == len(seedings)

    for feature in ("f0", "volume"):
        response = client.post(
            f"/sing_frame_{feature}",
            params={"speaker": 9},
            json={"score": body["score"], "frame_audio_query": query},
        )
        assert response.status_code == 200
        assert response.json() == query[feature]


@pytest.mark.parametrize("feature", ["f0", "volume"])
@pytest.mark.parametrize(("field", "value"), [("seed", -(2**31)), ("offset", -1)])
def test_シードとオフセットの変更が推論結果に反映される(
    client: TestClient, feature: str, field: str, value: int
) -> None:
    body = _seeded_sing_request()
    baseline = client.post(f"/sing_frame_{feature}", params={"speaker": 7}, json=body)
    assert baseline.status_code == 200

    body["frame_audio_query"]["phonemes"][1]["seeding"][field] = value
    response = client.post(f"/sing_frame_{feature}", params={"speaker": 7}, json=body)
    assert response.status_code == 200
    assert response.json() != baseline.json()


@pytest.mark.parametrize("feature", ["f0", "volume"])
def test_シードの省略とnullを補完して推論できる(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, feature: str
) -> None:
    body = _seeded_sing_request()
    baseline = client.post(f"/sing_frame_{feature}", params={"speaker": 7}, json=body)
    assert baseline.status_code == 200

    phonemes = body["frame_audio_query"]["phonemes"]
    del phonemes[1]["seeding"]
    phonemes[2]["seeding"] = None
    monkeypatch.setattr(
        "voicevox_engine.tts_pipeline.song_engine.randint", Mock(side_effect=[-11, -12])
    )

    response = client.post(f"/sing_frame_{feature}", params={"speaker": 7}, json=body)
    assert response.status_code == 200
    assert response.json() == baseline.json()


@pytest.mark.parametrize("feature", ["f0", "volume"])
def test_オフセットの異なる同じシードを警告して指定値で推論する(
    client: TestClient, caplog: pytest.LogCaptureFixture, feature: str
) -> None:
    body = _seeded_sing_request()
    body["frame_audio_query"]["phonemes"][2]["seeding"] = {"seed": -11, "offset": -1}

    with patch.object(
        MockCoreWrapper,
        "generate_initial_noise",
        wraps=MockCoreWrapper().generate_initial_noise,
    ) as generate_initial_noise:
        response = client.post(
            f"/sing_frame_{feature}", params={"speaker": 7}, json=body
        )

    assert response.status_code == 200
    assert generate_initial_noise.call_args_list == [
        call(2, -10, 0),
        call(3, -11, 0),
        call(3, -11, -1),
    ]
    assert "同じ楽譜内で指定されたシード値が重複しています。" in caplog.text


@pytest.mark.usefixtures("without_sing_phoneme_seed")
def test_古いコアでも同じシードを受け取って推論できる(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    body = _seeded_sing_request()
    body["frame_audio_query"]["phonemes"][2]["seeding"] = {"seed": -11}

    response = client.post("/sing_frame_f0", params={"speaker": 7}, json=body)

    assert response.status_code == 200
    assert "同じ楽譜内で指定されたシード値が重複しています。" in caplog.text


def test_音高が音素のフレーム数に満たない場合は音量を推論できない(
    client: TestClient,
) -> None:
    body = _seeded_sing_request()
    body["frame_audio_query"]["f0"].pop()

    response = client.post("/sing_frame_volume", params={"speaker": 7}, json=body)
    assert response.status_code == 400
    assert (
        response.json()["detail"]
        == "音素のフレーム数に対して音高の値が不足しています。"
    )
