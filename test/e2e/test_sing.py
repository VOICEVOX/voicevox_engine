"""歌唱のテスト。"""

from fastapi.testclient import TestClient
from syrupy.assertion import SnapshotAssertion

from test.utility import fixed_random_seed, hash_wave_floats_from_wav_bytes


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
    with fixed_random_seed(0):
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


def test_歌唱クエリのシードを再送すると音高と音量を再現できる(
    client: TestClient,
) -> None:
    # 楽譜とキャラクター ID から FrameAudioQuery を生成する
    score = {
        "notes": [
            {"key": None, "frame_length": 2, "lyric": ""},
            {"key": 60, "frame_length": 3, "lyric": "あ"},
            {"key": 62, "frame_length": 3, "lyric": "い"},
        ]
    }
    frame_audio_query_res = client.post(
        "/sing_frame_audio_query", params={"speaker": 9}, json=score
    )
    assert frame_audio_query_res.status_code == 200
    frame_audio_query = frame_audio_query_res.json()
    assert all(
        phoneme["seeding"]["seed"] is not None
        for phoneme in frame_audio_query["phonemes"]
    )

    # 楽譜と FrameAudioQuery から音高と音量を再生成する
    body = {"score": score, "frame_audio_query": frame_audio_query}
    sing_frame_f0_res = client.post("/sing_frame_f0", params={"speaker": 9}, json=body)
    assert sing_frame_f0_res.status_code == 200
    assert sing_frame_f0_res.json() == frame_audio_query["f0"]

    sing_frame_volume_res = client.post(
        "/sing_frame_volume", params={"speaker": 9}, json=body
    )
    assert sing_frame_volume_res.status_code == 200
    assert sing_frame_volume_res.json() == frame_audio_query["volume"]
