"""SongEngine のモック"""

from random import Random

from ...tts_pipeline.song_engine import (
    SongEngine,
)
from ..core.mock import MockCoreWrapper


class MockSongEngine(SongEngine):
    """製品版コア無しに歌声音声合成可能なモック版SongEngine"""

    def __init__(self) -> None:
        super().__init__(MockCoreWrapper())
        # CPUによる音高の計算誤差でスナップショットの丸め結果が変わらないシードを使う。
        self._random = Random(15)

    def _sample_phoneme_seeds(self, candidates: range, count: int) -> list[int]:
        candidate_count = max(2048, count)
        candidate_start = -(candidate_count // 2)
        candidate_stop = candidate_start + candidate_count
        sample_candidates = range(
            max(candidates.start, candidate_start), min(candidates.stop, candidate_stop)
        )
        return self._random.sample(sample_candidates, count)
