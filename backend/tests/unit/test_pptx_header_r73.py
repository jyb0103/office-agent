"""R73：内容页长标题换行时，副标题必须落在标题框底部之下，不得与第二行重叠。"""
import re

from backend.app.services import pptx_utils as p


def _geom(shape: str) -> tuple[int, int, int, int]:
    m = re.search(
        r'<a:off x="(\d+)" y="(\d+)"/><a:ext cx="(\d+)" cy="(\d+)"', shape
    )
    assert m, shape[:160]
    return tuple(int(v) for v in m.groups())  # type: ignore[return-value]


def test_long_title_two_lines_pushes_subtitle_down():
    title = "纯电占比从 65.4% 回落到 62.3%，插混与增程在 12—18 万元区间上量最快"
    shapes, _ = p._header(
        1,
        p._palette("极简"),
        12192000,
        title,
        subtitle="示例口径 | Q1 新能源内部车型结构对照",
    )
    # [标题, 强调短线, 副标题]
    tx, ty, _, tcy = _geom(shapes[0])
    sx, sy, _, scy = _geom(shapes[2])
    assert tcy >= 2 * int(2700 * 127 * 0.98), "长标题应预留两行高度"
    assert sy >= ty + tcy, "副标题不得压入两行标题区域"
    # 副标题底边不能越过正文起始线（带副题版式正文 top=2320000）
    assert sy + scy <= 2320000, "副标题下移后仍须给正文留出空间"
    assert tx == sx == p._MARGIN_X


def test_short_title_keeps_single_line_layout():
    shapes, _ = p._header(
        1, p._palette("极简"), 12192000, "核心结论", subtitle="一句话副标题"
    )
    _, ty, _, tcy = _geom(shapes[0])
    _, sy, _, scy = _geom(shapes[2])
    assert tcy == 780000
    assert sy == ty + 690000
    assert sy + scy <= 2320000