"""FastAPI responses"""

import os
from collections.abc import Mapping
from typing import BinaryIO

from fastapi.responses import StreamingResponse


class FileObjectResponse(StreamingResponse):
    """
    開いているファイルオブジェクトをレスポンスとして返すStreamingResponseのラッパー

    ファイルのcloseはレスポンスの終了後に行われるように呼び出し側で管理する必要がある
    ファイルの先頭へのseekは自動的に行われる
    """

    def __init__(
        self,
        file_obj: BinaryIO,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ):
        header: dict[str, str] = {}
        if headers is not None:
            header |= headers

        file_size = os.fstat(file_obj.fileno()).st_size
        header["content-length"] = str(file_size)
        file_obj.seek(0)

        content = (chunk for chunk in iter(lambda: file_obj.read(64 * 1024), b""))

        super().__init__(content, status_code, header, media_type)
