"""投喂作业：扫页、裁定、记账、隔离。

切口 07 · 同序双头争用（页型 0xa7）的选定口径是「同序双头争用禁双写正式卷」：
同逻辑序号（epoch, lsn）的页头只允许一枚进正式段卷台账，甲乙两路并发携带
互斥载荷撞同一序号时，在 BEGIN IMMEDIATE 写锁下按先到先占裁定——首达合规头
立即转正，后到冲突头硬拒并进隔离廊，绝不双写。
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from walseg.store.repos import (
    IngestRepo,
    JournalRepo,
    QuarantineRepo,
    SegmentHeadRepo,
    SegmentRepo,
    VolumeRepo,
)
from walseg.store.sqlite_store import SqliteStore
from walseg.wal.page_codec import summarize_records
from walseg.wal.segment_scan import scan_segment_bytes

DUAL_HEAD_CODE = "DUAL_HEAD_LSN"
POLICY = "first_wins_reject_late"


class IngestRejected(Exception):
    """投喂前置校验失败（段卷不存在 / 配额超限），路由层转为 ok:false。"""


@dataclass(slots=True)
class IngestOutcome:
    job_key: str
    good_pages: int
    bad_pages: int
    conflict_pages: int
    state: str
    write_state: str
    formal_heads: int
    used_pages: int


def page_sha(page_bytes: bytes) -> str:
    return hashlib.sha256(page_bytes).hexdigest()


class IngestPipeline:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store
        self.jobs = IngestRepo(store)
        self.volumes = VolumeRepo(store)
        self.segments = SegmentRepo(store)
        self.heads = SegmentHeadRepo(store)
        self.journal = JournalRepo(store)
        self.quarantine = QuarantineRepo(store)

    def run(
        self,
        operator_id: int,
        vol_key: str,
        source_name: str,
        raw: bytes,
        strict_crc: bool = True,
    ) -> IngestOutcome:
        rows = scan_segment_bytes(raw, strict_crc=strict_crc)
        job_key = f"ing-{secrets.token_hex(6)}"

        # 读-裁定-写全部在同一写锁事务内完成：双路并发抢同一序号时不会各自读到空台账。
        with self.store.immediate() as conn:
            volume = self.volumes.by_key(vol_key)
            if volume is None:
                raise IngestRejected("段卷不存在")
            volume_id = int(volume["id"])
            page_count = len(rows)
            quota = int(volume["quota_pages"])
            used = int(volume["used_pages"])
            if used + page_count > quota:
                # 预检在本卷写锁内复算：并发追加不会把卷推过配额。
                raise IngestRejected("段卷配额将超限")
            job_id = self.jobs.create_job(job_key, operator_id, volume_id, source_name)

            good = 0
            bad = 0
            conflicts = 0
            accepted_new = 0
            accepted_replay = 0
            max_epoch = 0
            max_lsn = 0
            for row in rows:
                if row.ok and row.page is not None:
                    good += 1
                    header = row.page.header
                    max_epoch = max(max_epoch, header.epoch)
                    max_lsn = max(max_lsn, header.lsn)
                    chunk = raw[row.offset : row.offset + 512]
                    sha = page_sha(chunk)
                    preview = summarize_records(row.page.records)
                    held = self.heads.get(volume_id, header.lsn)
                    if held is None:
                        seg_no = header.epoch or 1
                        self.heads.insert(
                            volume_id,
                            header.lsn,
                            header.epoch,
                            seg_no,
                            header.page_type,
                            sha,
                            job_id,
                            operator_id,
                        )
                        accepted_new += 1
                        self.jobs.add_page_row(job_id, row.index, header.lsn, "accept", None, preview)
                        self.journal.append(
                            volume_id,
                            seg_no,
                            header.lsn,
                            "head_formal",
                            f"{source_name}:LSN {header.lsn} 先到先占",
                        )
                    elif held["page_sha"] == sha:
                        # 同一页头的幂等重投：不增账、不隔离、不冒充独占。
                        accepted_replay += 1
                        self.jobs.add_page_row(job_id, row.index, header.lsn, "replay", None, preview)
                        self.journal.append(
                            volume_id,
                            int(held["seg_no"]),
                            header.lsn,
                            "head_replay",
                            f"{source_name}:LSN {header.lsn} 同头重投不增账",
                        )
                    else:
                        conflicts += 1
                        self.jobs.add_page_row(job_id, row.index, header.lsn, "conflict", DUAL_HEAD_CODE, preview)
                        self.quarantine.add(volume_id, row.index, DUAL_HEAD_CODE, chunk.hex())
                else:
                    bad += 1
                    code = row.code or "UNKNOWN"
                    self.jobs.add_page_row(job_id, row.index, None, "reject", code, [])
                    chunk = raw[row.offset : row.offset + 512] if row.offset + 512 <= len(raw) else b""
                    self.quarantine.add(volume_id, row.index, code, chunk.hex())

            if accepted_new:
                write_state = "formal"
            elif accepted_replay:
                write_state = "replay_only"
            elif conflicts:
                write_state = "rejected_conflict"
            else:
                write_state = "none"
            state = "done" if bad == 0 and conflicts == 0 else (
                "done_with_conflicts" if conflicts else "done_with_rejects"
            )
            self.jobs.finish_job(job_id, state, good, bad, write_state=write_state, conflicts=conflicts)

            # 用量账 = 基线 + 正式头数（隔离与冲突头不进账），三张面同源。
            formal_heads = self.heads.count_for_volume(volume_id)
            baseline = int(volume["baseline_pages"] or 0)
            self.volumes.set_used_pages(volume_id, baseline + formal_heads)

            if accepted_new:
                page_count = good + bad
                formal_ok = bad == 0 and conflicts == 0
                # 只有真正落了正式头的作业才能写段元数据：落选冲突作业不得覆写胜出方归属。
                self.segments.upsert_segment(
                    volume_id,
                    seg_no=max_epoch or 1,
                    epoch=max_epoch or 1,
                    path_label=source_name,
                    byte_size=len(raw),
                    page_count=page_count,
                    formal_status="formal" if formal_ok else "mixed",
                )
            elif rows and bad:
                # 纯坏页作业仍要留痕，但标 mixed 且不冒充正式段。
                self.segments.upsert_segment(
                    volume_id,
                    seg_no=max_epoch or 1,
                    epoch=max_epoch or 1,
                    path_label=source_name,
                    byte_size=len(raw),
                    page_count=good + bad,
                    formal_status="mixed",
                )
            self.journal.append(
                volume_id,
                max_epoch or 1,
                max_lsn,
                "ingest",
                f"{source_name}:{good}/{good + bad} conflict={conflicts} used={baseline + formal_heads}",
            )

        return IngestOutcome(
            job_key=job_key,
            good_pages=good,
            bad_pages=bad,
            conflict_pages=conflicts,
            state=state,
            write_state=write_state,
            formal_heads=formal_heads,
            used_pages=baseline + formal_heads,
        )
