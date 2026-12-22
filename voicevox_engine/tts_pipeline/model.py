"""
音声合成機能に関して API と ENGINE 内部実装が共有するモデル（データ構造）

モデルの注意点は `voicevox_engine/model.py` の module docstring を確認すること。
"""

from enum import Enum
from typing import Annotated, NewType, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

NoteId = NewType("NoteId", str)


class Mora(BaseModel):
    """モーラ（子音＋母音）ごとの情報。"""

    model_config = ConfigDict(validate_assignment=True)

    text: str = Field(description="文字")
    consonant: str | SkipJsonSchema[None] = Field(
        default=None, description="子音の音素"
    )
    consonant_length: Annotated[float, Field(ge=0)] | SkipJsonSchema[None] = Field(
        default=None, description="子音の長さ"
    )
    vowel: str = Field(description="母音の音素")
    vowel_length: float = Field(ge=0, description="母音の長さ")
    pitch: float = Field(description="音高")

    def __hash__(self) -> int:
        """内容に対して一意なハッシュ値を返す。"""
        # NOTE: lru_cache がユースケースのひとつ
        items = [
            (k, tuple(v)) if isinstance(v, list) else (k, v)
            for k, v in self.__dict__.items()
        ]
        return hash(tuple(sorted(items)))


class AccentPhrase(BaseModel):
    """アクセント句ごとの情報。"""

    moras: list[Mora] = Field(description="モーラのリスト")
    accent: int = Field(ge=1, description="アクセント箇所")
    pause_mora: Mora | SkipJsonSchema[None] = Field(
        default=None,
        description="アクセント句の末尾につく無音モーラ。null の場合は無音モーラを付けない。",
    )
    is_interrogative: bool = Field(default=False, description="疑問系かどうか")

    @model_validator(mode="after")
    def validate_accent(self) -> Self:
        """アクセント箇所がモーラ数以下であることを検証する。"""
        if self.accent > len(self.moras):
            msg = f"アクセント箇所はモーラ数以下でなければいけません: {self.accent}"
            raise ValueError(msg)
        return self

    def __hash__(self) -> int:
        """内容に対して一意なハッシュ値を返す。"""
        # NOTE: lru_cache がユースケースのひとつ
        items = [
            (k, tuple(v)) if isinstance(v, list) else (k, v)
            for k, v in self.__dict__.items()
        ]
        return hash(tuple(sorted(items)))


class Note(BaseModel):
    """音符ごとの情報。"""

    id: NoteId | None = Field(default=None, description="ID")
    key: int | SkipJsonSchema[None] = Field(default=None, description="音階")
    frame_length: int = Field(description="音符のフレーム長")
    lyric: str = Field(description="音符の歌詞")


class Score(BaseModel):
    """楽譜情報。"""

    notes: list[Note] = Field(description="音符のリスト")


class Seeding(BaseModel):
    """乱数のシード設定。"""

    seed: int = Field(
        ge=-(2**31),
        le=2**31 - 1,
        description="乱数シード値。同じ楽譜内では音素ごとに異なる値が望ましい。",
    )
    offset: int = Field(
        ge=-(2**31),
        le=2**31 - 1,
        description="乱数列のオフセット。シード値から生成される乱数列を先頭から何フレーム分ずらして使うかを表す。",
    )


class FramePhoneme(BaseModel):
    """音素の情報。"""

    phoneme: str = Field(description="音素")
    frame_length: int = Field(description="音素のフレーム長")
    note_id: NoteId | None = Field(default=None, description="音符のID")
    seeding: Seeding | None = Field(
        default=None,
        description="乱数のシード設定。null の場合は同じ入力でも結果が変わる。",
    )


class FrameAudioQuery(BaseModel):
    """フレームごとの音声合成用のクエリ。"""

    f0: list[float] = Field(description="フレームごとの基本周波数")
    volume: list[float] = Field(description="フレームごとの音量")
    phonemes: list[FramePhoneme] = Field(description="音素のリスト")
    tension: list[float] = Field(
        default_factory=lambda data: (
            [0.0] * sum(phoneme.frame_length for phoneme in data["phonemes"])
        ),
        description="フレームごとのテンション。省略時は全フレームを 0.0 とする。",
    )
    volumeScale: float = Field(description="全体の音量")
    outputSamplingRate: int = Field(description="音声データの出力サンプリングレート")
    outputStereo: bool = Field(description="音声データをステレオ出力するか否か")

    @model_validator(mode="after")
    def validate_tension(self) -> Self:
        """テンションの数が音素の合計フレーム数と一致することを検証する。"""
        if len(self.tension) != sum(phoneme.frame_length for phoneme in self.phonemes):
            msg = "テンションの数は音素の合計フレーム数と一致する必要があります。"
            raise ValueError(msg)
        return self


class ParseKanaErrorCode(Enum):
    """AquesTalk 風記法のパースエラーメッセージ。"""

    # TODO: クラス名がこの機能に最適か検討

    UNKNOWN_TEXT = "判別できない読み仮名があります: {text}"
    ACCENT_TOP = "句頭にアクセントは置けません: {text}"
    ACCENT_TWICE = "1つのアクセント句に二つ以上のアクセントは置けません: {text}"
    ACCENT_NOTFOUND = "アクセントを指定していないアクセント句があります: {text}"
    EMPTY_PHRASE = "{position}番目のアクセント句が空白です"
    INTERROGATION_MARK_NOT_AT_END = "アクセント句末以外に「？」は置けません: {text}"
    INFINITE_LOOP = "処理時に無限ループになってしまいました...バグ報告をお願いします。"
