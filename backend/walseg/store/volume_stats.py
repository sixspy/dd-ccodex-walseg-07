"""段卷统计面板数据与三面一致性探针。"""

from __future__ import annotations

from typing import Any

from walseg.store.repos import QuarantineRepo, SegmentHeadRepo, SegmentRepo, VolumeRepo
from walseg.store.sqlite_store import SqliteStore

DUAL_HEAD_CODE = "DUAL_HEAD_LSN"


def volume_dashboard(store: SqliteStore, vol_key: str) -> dict[str, Any] | None:
    vol_repo = VolumeRepo(store)
    vol = vol_repo.by_key(vol_key)
    if vol is None:
        return None
    volume_id = int(vol["id"])
    segments = SegmentRepo(store).list_for_volume(volume_id)
    heads = SegmentHeadRepo(store).list_for_volume(volume_id)
    quarantine = QuarantineRepo(store).list_for_volume(volume_id)
    formal_pages = sum(int(s.get("page_count") or 0) for s in segments if s.get("formal_status") == "formal")
    mixed_pages = sum(int(s.get("page_count") or 0) for s in segments if s.get("formal_status") == "mixed")
    used = int(vol["used_pages"])
    baseline = int(vol["baseline_pages"] or 0)
    quota = int(vol["quota_pages"])
    headroom = max(0, quota - used)
    return {
        "vol_key": vol_key,
        "shard_id": int(vol["shard_id"]),
        "quota_pages": quota,
        "used_pages": used,
        "baseline_pages": baseline,
        "formal_heads": len(heads),
        "expected_used_pages": baseline + len(heads),
        "headroom_pages": headroom,
        "segment_count": len(segments),
        "formal_page_estimate": formal_pages,
        "mixed_page_estimate": mixed_pages,
        "quarantine_rows": len(quarantine),
        "quarantine_dual_head_rows": sum(1 for q in quarantine if q.get("error_code") == DUAL_HEAD_CODE),
        "status": vol["status"],
        "note": vol["note"],
    }


def all_volume_cards(store: SqliteStore) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for vol in VolumeRepo(store).list_volumes():
        board = volume_dashboard(store, vol["vol_key"])
        if board is not None:
            cards.append(board)
    return cards


def volume_consistency(store: SqliteStore, vol_key: str) -> dict[str, Any]:
    """三张面（序号独占台账 / 段卷账实 / 写入者状态灯）同源核对。

    验收口径：任一面与台账不同源即判假绿，整卷不通过。
    """
    vol = VolumeRepo(store).by_key(vol_key)
    if vol is None:
        return {"vol_key": vol_key, "ok": False, "reason": "段卷不存在", "checks": []}
    volume_id = int(vol["id"])
    board = volume_dashboard(store, vol_key) or {}
    heads = SegmentHeadRepo(store).list_for_volume(volume_id)
    lsn_counts: dict[int, int] = {}
    for head in heads:
        lsn_counts[int(head["lsn"])] = lsn_counts.get(int(head["lsn"]), 0) + 1
    duplicated = sorted(lsn for lsn, count in lsn_counts.items() if count > 1)

    jobs = store.fetchall(
        """
        SELECT j.id, j.job_key, j.write_state, j.good_pages, j.conflict_pages,
               COUNT(h.id) AS formal_heads
        FROM ingest_jobs j
        LEFT JOIN segment_heads h ON h.owner_job_id = j.id
        WHERE j.volume_id = ?
        GROUP BY j.id
        """,
        (volume_id,),
    )
    lights: list[dict[str, Any]] = []
    for job in jobs:
        owned = int(job["formal_heads"])
        write_state = str(job["write_state"])
        # 状态灯规则：formal 只能落在确实持有正式头的作业上；
        # 被判要的冲突作业必须挂红灯且正式头为零。
        lights_ok = (write_state != "formal" or owned > 0) and (write_state != "rejected_conflict" or owned == 0)
        lights.append(
            {
                "job_key": job["job_key"],
                "write_state": write_state,
                "formal_heads": owned,
                "ok": lights_ok,
            }
        )

    checks = [
        {
            "face": "sequence_exclusive",
            "ok": not duplicated,
            "detail": "同逻辑序号双正式头" if duplicated else "每个逻辑序号仅一枚正式头",
            "duplicated_lsns": duplicated,
        },
        {
            "face": "formal_volume_accounting",
            "ok": int(board.get("used_pages", -1)) == int(board.get("expected_used_pages", -2)),
            "detail": f"used_pages={board.get('used_pages')} expected={board.get('expected_used_pages')}",
        },
        {
            "face": "writer_status_lights",
            "ok": all(light["ok"] for light in lights),
            "detail": "写入者状态灯与正式头归属一致" if all(light["ok"] for light in lights) else "存在状态灯假绿",
            "lights": lights,
        },
        _segment_ownership_check(store, volume_id),
    ]
    return {
        "vol_key": vol_key,
        "ok": all(check["ok"] for check in checks),
        "policy": "first_wins_reject_late",
        "checks": checks,
    }


def _segment_ownership_check(store: SqliteStore, volume_id: int) -> dict[str, Any]:
    """段行归属面：段路径标签必须来自持有正式头的作业，落选冲突作业不得覆写。"""
    segments = SegmentRepo(store).list_for_volume(volume_id)
    owners = {
        str(row["source_name"])
        for row in store.fetchall(
            "SELECT DISTINCT j.source_name FROM ingest_jobs j "
            "JOIN segment_heads h ON h.owner_job_id = j.id WHERE j.volume_id = ?",
            (volume_id,),
        )
    }
    stray: list[str] = []
    for seg in segments:
        label = str(seg.get("path_label") or "")
        if str(seg.get("formal_status")) == "formal" and label not in owners:
            # 种子段由 bootstrap 直接落账，不在 ingest 作业表里。
            if store.fetchone(
                "SELECT 1 FROM segment_heads WHERE volume_id = ? AND source = 'seed'", (volume_id,)
            ) is None:
                stray.append(label)
    return {
        "face": "segment_ownership",
        "ok": not stray,
        "detail": "段行归属与正式头作业一致" if not stray else f"正式段行来自非胜出作业: {stray}",
    }


def quota_state(used: int, quota: int) -> str:
    if quota <= 0:
        return "unknown"
    ratio = used / quota
    if ratio >= 1.0:
        return "full"
    if ratio >= 0.85:
        return "warn"
    return "ok"


def narrate_quota(used: int, quota: int) -> str:
    state = quota_state(used, quota)
    if state == "full":
        return "段卷已达配额上限，新投喂将被拒绝"
    if state == "warn":
        return "段卷接近配额，请优先清理混收段"
    return "段卷配额充足"