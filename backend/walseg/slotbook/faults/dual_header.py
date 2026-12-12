"""切口 07 · 页型 0xa7。

选定口径：同序双头争用禁双写正式卷（先到先占，后到冲突硬拒并进隔离廊）。
"""

CUT_ID = 7
PAGE_TYPE = 0xa7
SLUG = 'dual_header'
TITLE = '双头争用同 LSN'
SYMPTOM = '两枚页头占据同一 LSN 槽'
H3_AXIS = "拒页 vs 隔离页卷"
POLICY = 'first_wins_reject_late'


def wired() -> bool:
    return True
