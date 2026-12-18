#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""store.py — 记录落盘（恒定 LF、路径白名单、快照分级）。

落盘布局：
    <root>/<session_id>/calls.jsonl            每调用一行（per-call 记录）
    <root>/<session_id>/events.jsonl           Agent 事件（type=tool / progress）
    <root>/<session_id>/session.json           per-session 聚合快照
    <root>/<session_id>/snapshots/<rid>.json   原始请求/响应体（仅 snapshot=full）
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from .hashing import sha256_bytes
from .records import PerCallRecord, PerSessionRecord

_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_LOCK_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}


def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _LOCK_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """原子覆写：先写同目录临时文件再 os.replace，避免并发读到半截 JSON（含 Windows 短暂占用重试）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(data)
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.005 * (attempt + 1))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _safe_id(value: str, what: str) -> str:
    """路径安全：只放行白名单字符，其余一律拒绝（fail-closed）。"""
    text = str(value or "")
    if not text or text in {".", ".."} or not _ID_RE.match(text):
        raise ValueError(f"非法 {what}：{value!r}（只允许 A-Za-z0-9._-）")
    return text


def _dump(obj) -> bytes:
    """确定性序列化 + 恒定 LF。"""
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


class RecordStore:
    def __init__(self, root, snapshot: str = "hash", max_snapshot_bytes: int = 262144) -> None:
        self.root = Path(root)
        self.snapshot = snapshot
        self.max_snapshot_bytes = int(max_snapshot_bytes)

    # ---------------------------------------------------------------- 路径
    def session_dir(self, session_id: str) -> Path:
        return self.root / _safe_id(session_id, "session_id")

    def calls_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "calls.jsonl"

    def events_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "events.jsonl"

    def session_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "session.json"

    # ---------------------------------------------------------------- 写
    def append_call(self, rec: PerCallRecord) -> Path:
        path = self.calls_path(rec.session_id)
        with _lock_for(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as fh:
                fh.write(_dump(rec.to_dict()))
        return path

    def append_event(self, session_id: str, payload: dict) -> Path:
        path = self.events_path(session_id)
        with _lock_for(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as fh:
                fh.write(_dump(payload))
        return path

    def write_session(self, rec: PerSessionRecord) -> Path:
        path = self.session_path(rec.session_id)
        with _lock_for(path):
            _atomic_write_bytes(path, _dump(rec.to_dict()))
        return path

    def write_snapshot(self, session_id: str, request_id: str, payload: dict) -> str | None:
        """snapshot=full 时落原始请求/响应体；超限则截断并标记（保留全文哈希）。"""
        if self.snapshot != "full":
            return None
        rid = _safe_id(request_id, "request_id")
        path = self.session_dir(session_id) / "snapshots" / f"{rid}.json"
        raw = _dump(payload)
        with _lock_for(path):
            if len(raw) <= self.max_snapshot_bytes:
                _atomic_write_bytes(path, raw)
                return str(path)
            head = raw[: self.max_snapshot_bytes].decode("utf-8", errors="replace")
            _atomic_write_bytes(
                path,
                _dump(
                    {
                        "truncated": True,
                        "original_bytes": len(raw),
                        "sha256": sha256_bytes(raw),
                        "raw_head": head,
                    }
                ),
            )
        return str(path)

    # ---------------------------------------------------------------- 读（复核用）
    def read_calls(self, session_id: str) -> list[dict]:
        return self._read_jsonl(self.calls_path(session_id))

    def read_events(self, session_id: str) -> list[dict]:
        return self._read_jsonl(self.events_path(session_id))

    def read_session(self, session_id: str) -> dict:
        path = self.session_path(session_id)
        if not path.is_file():
            return {}
        return json.loads(path.read_bytes().decode("utf-8"))

    @staticmethod
    def _read_jsonl(path: Path) -> list[dict]:
        if not path.is_file():
            return []
        rows = []
        for line in path.read_bytes().decode("utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows
