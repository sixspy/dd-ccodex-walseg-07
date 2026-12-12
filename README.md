# WAL 段实验室 · walseg

## 所属领域

- **领域**：系统与存储
- **子方向**：畸形字节流对抗编解码
- **场景**：数据库 WAL 段文件（512 字节定长页、TLV 变长记录、页脚 CRC）

## 一键起栈

```bash
docker compose up -d --build
```

浏览器访问 `http://127.0.0.1:15417/`。

环境变量：`WALSEG_DB` 默认 `data/walseg.sqlite`（容器内为 `/data/walseg.sqlite`）。

## 开发自检

```bash
set PYTHONPATH=backend
set WALSEG_DB=data/walseg.sqlite
set WALSEG_FIXTURES=fixtures
uvicorn walseg.app:app --port 15411
pytest -q
python scripts/count_loc.py
```

## 登录

- 账号：`walseg01`
- 密码：`walseg01`

## 主链路

段卷列表 → 字节投喂 → TLV 解码预览 → 回放日志册。页级畸形由编解码层拒收或隔离，正式段与隔离廊分册记账。

## 切口 07 · 同序双头争用（walseg-07 / WS-DHD-07）

**选定口径：同序双头争用禁双写正式卷。** 口径一旦落定不再改口。

- 同一逻辑序号（`epoch, lsn`）只允许一枚正式页头进正式段卷台账（`segment_heads` 表
  `UNIQUE(volume_id, lsn)`）。
- 两路会话携带互斥载荷并发投喂同一序号时，读-裁定-写全程在 `BEGIN IMMEDIATE` 写锁内完成：
  **首达合规页头先到先占立即转正**；**后到互斥页头硬拒，进隔离廊（错误码 `DUAL_HEAD_LSN`），
  不写正式卷、不覆写段行归属**。
- 同一页头字节重投为幂等：只记 `replay` 行，不增账、不进隔离。
- 用量账 `used_pages = baseline_pages + 正式头数`；冲突头与畸形页一律不进账。

三张面同源：`GET /api/volumes/{vol_key}/consistency` 同时核对
`sequence_exclusive`（序号独占）、`formal_volume_accounting`（段卷账实）、
`writer_status_lights`（写入者状态灯）、`segment_ownership`（段行归属），任一不过即判假绿。

复现与验收：

```bash
python scripts/make_dhd07_fixtures.py          # 生成 fixtures/pages/ws_dhd07_*.bin
pytest -q tests/test_dual_header.py            # 顺序/并发/高并发/幂等四组用例
python scripts/load_dhd07.py --base http://127.0.0.1:15411 --rounds 15 --writers 8
```

压测两轴同过才判 PASS：零分叉落卷 + 账实同源（账实轴），p99 墙钟尾延迟 ≤ 预算（默认 2500ms，时延轴）。
