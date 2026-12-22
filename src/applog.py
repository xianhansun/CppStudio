#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""轻量运行日志：只记录非致命异常与失败路径，便于现场排查（仅本地文件，不上传）。

约定：
- 日志目录默认 ``<安装根>/logs``，可用环境变量 ``CPPSTUDIO_LOG_DIR`` 覆盖
  （自测即通过该变量把日志隔离到 ``.tmp/logs``，避免污染用户日志）；
- 文件名固定 ``cppstudio.log``，按 512KB 轮转，保留 1 份历史；
- 日志目录不可写（只读盘/权限不足）时自动退化为不写文件，绝不让日志失败
  影响主流程；
- 只记录路径、异常类型与摘要，不记录源码内容与用户输入正文。
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import paths

LOGGER_NAME = "cppstudio"
MAX_BYTES = 512 * 1024
BACKUP_COUNT = 1

_logger: logging.Logger | None = None
_handler_path: Path | None = None
_excepthook_installed = False


def log_dir() -> Path:
    """日志目录：优先环境变量 CPPSTUDIO_LOG_DIR，否则 <安装根>/logs。"""
    env = os.environ.get("CPPSTUDIO_LOG_DIR", "").strip()
    if env:
        return Path(env)
    return paths.PROJECT_ROOT / "logs"


def _target_file() -> Path:
    return log_dir() / "cppstudio.log"


def _ensure_configured() -> logging.Logger:
    global _logger, _handler_path
    target = _target_file()
    if _logger is None or _handler_path != target:
        lg = logging.getLogger(LOGGER_NAME)
        lg.setLevel(logging.INFO)
        lg.propagate = False
        for old in list(lg.handlers):
            lg.removeHandler(old)
            try:
                old.close()
            except Exception:                 # 关闭旧处理器失败不影响后续
                pass
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(str(target), maxBytes=MAX_BYTES,
                                          backupCount=BACKUP_COUNT, encoding="utf-8")
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s [%(name)s] %(message)s"))
            lg.addHandler(handler)
        except (OSError, ValueError, TypeError):
            lg.addHandler(logging.NullHandler())
        _logger = lg
        _handler_path = target
    return _logger


def get_logger(name: str = "") -> logging.Logger:
    """返回 ``cppstudio`` 命名空间下的日志器；目录/环境变化时会自动重配。"""
    base = _ensure_configured()
    return base.getChild(name) if name else base


def install_excepthook() -> None:
    """记录未捕获异常后交回原处理器（控制台仍能看到原始 traceback）。"""
    global _excepthook_installed
    if _excepthook_installed:
        return
    original = sys.excepthook

    def hook(exc_type, exc, tb):
        try:
            get_logger("uncaught").error("未捕获异常: %s", exc_type.__name__,
                                         exc_info=(exc_type, exc, tb))
        except Exception:
            pass
        original(exc_type, exc, tb)

    sys.excepthook = hook
    _excepthook_installed = True
