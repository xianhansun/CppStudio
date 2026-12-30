"""Preserve file identity while checking the editor's disk snapshot."""
import os
from pathlib import Path


def _overwrite(stream, data: bytes):
    stream.seek(0)
    if stream.write(data) != len(data):
        raise OSError("文件未完整写入")
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())


def _python_save_bytes(path: Path, expected: bytes | None, data: bytes):
    # None means Save As selected a non-existent path. Never truncate a file
    # that appeared after the dialog, or recreate a deleted source silently.
    if expected is None:
        with path.open("xb", buffering=0) as stream:
            _overwrite(stream, data)
        return
    with path.open("r+b", buffering=0) as stream:
        if stream.read() != expected:
            raise OSError("磁盘文件已被其他程序修改，已停止保存。请另存为新文件后核对差异。")
        try:
            _overwrite(stream, data)
        except OSError as failure:
            try:
                _overwrite(stream, expected)
            except OSError as recovery:
                raise OSError(f"写入失败（{failure}），恢复也失败（{recovery}）。"
                              "文件可能不完整，请立即另存为新文件。") from failure
            raise OSError(f"写入失败，已恢复原内容。{failure}") from failure

try:
    from cppstudio_native import read_bytes, save_bytes
except ModuleNotFoundError as exc:
    if exc.name != "cppstudio_native":
        raise
    save_bytes = _python_save_bytes
    read_bytes = Path.read_bytes
