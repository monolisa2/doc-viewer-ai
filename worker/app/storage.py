"""파일 저장소. web/lib/storage.ts 와 같은 키 규칙을 쓴다.
키: {user_id}/{document_id}/original.{ext}, {user_id}/{document_id}/converted.pdf
S3 호환 저장소로 바꿀 때는 같은 메서드를 가진 클래스를 만들어 get_storage() 에서 고른다."""
import os
import shutil
from pathlib import Path

from . import config


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("invalid storage key")
        return p

    def read(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def put_file(self, key: str, src: Path) -> None:
        dst = self.path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + f".tmp-{os.getpid()}")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)

    def delete(self, key: str) -> None:
        try:
            self.path(key).unlink()
        except FileNotFoundError:
            pass

    def exists_prefix(self, prefix: str) -> bool:
        return self.path(prefix).exists()


_storage: LocalStorage | None = None


def get_storage() -> LocalStorage:
    global _storage
    if _storage is None:
        _storage = LocalStorage(config.FILE_STORAGE_DIR)
    return _storage


def converted_key(user_id: str, doc_id: str) -> str:
    return f"{user_id}/{doc_id}/converted.pdf"
