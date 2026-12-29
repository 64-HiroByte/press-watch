"""robots確認と全月保存で共有する合成HTTP応答"""

from email.message import Message
from io import BytesIO


class Response(BytesIO):
    """合成HTTP応答"""

    def __init__(self, body: bytes, content_type: str = 'text/plain') -> None:
        """本文とメディア型を保持

        Args:
            body: 応答本文
            content_type: 応答のメディア型
        """
        super().__init__(body)
        self.headers = Message()
        self.headers['Content-Type'] = content_type
        self.code, self.msg = 200, 'OK'

    def getcode(self) -> int:
        """応答ステータスを返却

        Returns:
            この合成応答のHTTPステータス
        """
        return self.code

    def info(self) -> Message:
        """実openerが参照する応答ヘッダーを返却

        Returns:
            この合成応答のヘッダー
        """
        return self.headers
