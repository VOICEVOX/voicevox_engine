"""歌唱のテスト。"""

from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import hash_wave_floats_from_wav_bytes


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
    assert frame_audio_query_res.status_code == 200
    frame_audio_query = frame_audio_query_res.json()
    frame_count = sum(p["frame_length"] for p in frame_audio_query["phonemes"])
    assert frame_audio_query["tension"] == [0.0] * frame_count

    # FrameAudioQuery から音声波形を生成する
    frame_synthesis_res = client.post(
        "/frame_synthesis", params={"speaker": 7}, json=frame_audio_query
    )

    # リクエストが成功している
    assert frame_synthesis_res.status_code == 200

    # FileResponse 内の .wav から抽出された音声波形が一致する
    assert frame_synthesis_res.headers["content-type"] == "audio/wav"
    assert snapshot == hash_wave_floats_from_wav_bytes(frame_synthesis_res.read())

    # モック波形のクリッピングを避け、テンション変更による差を確認する。
    frame_audio_query["volumeScale"] = 0.05
    legacy_query = frame_audio_query.copy()
    del legacy_query["tension"]
    edited_query = {**frame_audio_query, "tension": [0.5] * frame_count}

    original = client.post(
        "/frame_synthesis", params={"speaker": 7}, json=frame_audio_query
    )
    legacy = client.post("/frame_synthesis", params={"speaker": 7}, json=legacy_query)
    edited = client.post("/frame_synthesis", params={"speaker": 7}, json=edited_query)
    assert original.status_code == legacy.status_code == edited.status_code == 200
    assert legacy.content == original.content
    assert edited.content != original.content

    original_volume = client.post(
        "/sing_frame_volume",
        params={"speaker": 7},
        json={"score": score, "frame_audio_query": frame_audio_query},
    )
    edited_volume = client.post(
        "/sing_frame_volume",
        params={"speaker": 7},
        json={"score": score, "frame_audio_query": edited_query},
    )
    assert original_volume.status_code == edited_volume.status_code == 200
    assert edited_volume.json() != original_volume.json()
