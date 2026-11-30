"""원본 저장소: /data/originals/ab/cd/<sha256>. 이름이 아니라 내용으로 저장해 같은 이름이 서로 덮어쓰지 않는다."""
from __future__ import annotations

import hashlib
import os
import tempfile


class FileBlobs:
    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _path(self, sha: str) -> str:
        if len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
            raise ValueError("잘못된 원본 키")
        return os.path.join(self.root, sha[:2], sha[2:4], sha)

    def put(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        path = self._path(sha)
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)   # 다 쓴 뒤에 이름을 바꿔 반쯤 쓴 파일이 남지 않게
        return sha

    def get(self, sha256: str) -> bytes:
        with open(self._path(sha256), "rb") as f:
            return f.read()

    def exists(self, sha256: str) -> bool:
        try:
            return os.path.exists(self._path(sha256))
        except ValueError:
            return False

    def delete(self, sha256: str) -> None:
        try:
            os.remove(self._path(sha256))
        except (FileNotFoundError, ValueError):
            pass
