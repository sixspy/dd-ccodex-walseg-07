"""冷启动灌种。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from walseg.settings import fixtures_dir
from walseg.ingest.pipeline import page_sha
from walseg.store.repos import (
    JournalRepo,
    OperatorRepo,
    QuarantineRepo,
    SegmentHeadRepo,
    SegmentRepo,
    VolumeRepo,
)
from walseg.store.sqlite_store import SqliteStore


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def ensure_seeded(store: SqliteStore) -> None:
    if store.fetchone("SELECT COUNT(*) AS c FROM operators")["c"] > 0:
        return
    seed_path = fixtures_dir() / "seed.json"
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    op_repo = OperatorRepo(store)
    vol_repo = VolumeRepo(store)
    seg_repo = SegmentRepo(store)
    head_repo = SegmentHeadRepo(store)
    journal = JournalRepo(store)
    for user in payload.get("operators", []):
        op_repo.insert(user["login"], user["display_name"], hash_password(user["password"]), user.get("role", "loader"))
    for vol in payload.get("volumes", []):
        seed_used = vol.get("used_pages", 0)
        store.execute(
            """
            INSERT INTO segment_volumes(vol_key, shard_id, quota_pages, used_pages, baseline_pages, status, note)
            VALUES (?,?,?,?,?,?,?)
            """,
            (
                vol["vol_key"],
                vol["shard_id"],
                vol["quota_pages"],
                seed_used,
                seed_used,
                vol.get("status", "open"),
                vol.get("note", ""),
            ),
        )
        row = vol_repo.by_key(vol["vol_key"])
        volume_id = int(row["id"])
        for seg in vol.get("segments", []):
            seg_repo.upsert_segment(
                volume_id,
                seg["seg_no"],
                seg["epoch"],
                seg["path_label"],
                seg.get("byte_size", 0),
                seg.get("page_count", 0),
                seg.get("formal_status", "formal"),
            )
            # 种子段同样占正式头台账：序号独占面与账实面必须同源。
            head_repo.insert(
                volume_id,
                int(seg.get("last_lsn", 0)),
                int(seg["epoch"]),
                int(seg["seg_no"]),
                0x01,
                page_sha(seg["path_label"].encode("utf-8")),
                None,
                None,
                source="seed",
            )
            journal.append(volume_id, seg["seg_no"], seg.get("last_lsn", 0), "seed_segment", seg.get("note", ""))
    for q in payload.get("quarantine_samples", []):
        row = vol_repo.by_key(q["vol_key"])
        if row is None:
            continue
        QuarantineRepo(store).add(int(row["id"]), q["page_index"], q["error_code"], q.get("raw_hex", ""))
