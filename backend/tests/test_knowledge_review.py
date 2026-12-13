"""知识灌入审查门禁的测试。

门禁是「不许乱塞东西」的兜底，所以测试要覆盖两类：
    1. 该拦的真的拦住了（不合格内容判 fail）；
    2. 不该拦的别误伤（合格内容判 pass）。

第 2 类同样重要——门禁太严会把正常内容也挡在门外，那等于没建门禁。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.knowledge_review import (  # noqa: E402
    ReviewVerdict,
    review_all,
    review_pack,
)


def good_pack(**overrides) -> dict:
    """一份应当通过审查的知识包。

    长度是刻意凑够的：门禁要求摘要 ≥30 字、正文 ≥600 字，
    样本太短会被门禁判 fail——那样测的就不是「门禁放行」而是「门禁拦人」了。
    """
    pack = {
        "id": "KB-TEST-01",
        "title": "合同签订前的条款核对",
        "category": "合同实务",
        "summary": "签合同不是签字，是逐条确认对方写的权利义务、退出方式和服务范围，把容易扯皮的地方提前问清楚。",
        "audience": "职场人",
        "updatedAt": "2026-12-06",
        "readMinutes": 6,
        "tags": ["合同", "条款", "核对"],
        "sections": [
            {
                "id": "read",
                "heading": "1. 先读义务，再看权利",
                "body": [
                    "合同的正文读起来枯燥，但义务条款往往藏在靠后的段落里。先把双方各自要做什么列成两栏，"
                    "逐条对照，任何一方承担的义务如果没有对应的权利，通常就是后面要争的地方。",
                    "签字之前把附件、补充协议和报价单一起看。附件里的服务范围和交付标准，"
                    "常常比正文更能决定这份合同实际值多少钱，报价单里的「按需另计」四个字尤其要盯住，"
                    "把它换算成具体金额再签。",
                ],
                "bullets": ["列出双方义务与权利两栏清单", "附件与正文一起读"],
            },
            {
                "id": "exit",
                "heading": "2. 退出方式与违约责任",
                "body": [
                    "退出条款写清楚三件事：什么情况下可以提前终止、提前终止要不要偿、"
                    "多久之内完成交接。这三条含糊，出问题时双方各说各话，最后往往要靠打官司解决。",
                    "违约责任要看触发条件和金额上限，同时解对方开出的违约金是否超过实际损失，"
                    "过高违约金在争议中可能被调整，不等于写了就能拿到，谈判时把这层预期说明白。",
                ],
                "bullets": ["明确终止条件、补偿与交接期限", "违约金有上限条款"],
            },
            {
                "id": "archive",
                "heading": "3. 留存与复核",
                "body": [
                    "签字后扫描留档，双方各执一份原件，原件放在固定位置，不要只存在某个人的电脑里，"
                    "换电脑或者离职时容易丢，补签一份的麻烦远大于当初多扫一次。",
                    "合同有生效条件和续期条款的，把关键日期写进提醒。到期前一个月复核一次，"
                    "不要等对方发通知才知道合同已经自动续了，续期通常还附带新的价格条款。",
                    "签署页之外还要留意骑缝章、页码和附件页数。对方把附件抽走、或者正文少了一页，"
                    "事后都很难主张。签完把整份合同从头翻一遍，确认页码连续、附件在末尾、"
                    "每页都有对方要求的标识，再各自签字或盖章。",
                ],
                "bullets": ["双方各执一份原件并扫描留档", "关键日期设提醒"],
            },
        ],
        "sources": [
            {
                "title": "中华人民共和国合同法（现行）",
                "publisher": "中国人大网",
                "url": "https://www.npc.gov.cn/",
                "origin": "cn",
            }
        ],
        "resources": [
            {
                "name": "合同条款核对清单",
                "filename": "合同条款核对清单.md",
                "description": "签字前逐项对照。",
                "content": "# 合同条款核对清单\n\n- [ ] 义务与权利两栏已对齐\n- [ ] 退出方式明确\n",
            }
        ],
    }
    pack.update(overrides)
    return pack


def codes(result) -> set[str]:
    return {issue.code for issue in result.issues}


def test_good_pack_passes() -> None:
    result = review_pack(good_pack())
    assert result.verdict is ReviewVerdict.PASS, result.summary()
    assert result.passed


def test_missing_title_fails() -> None:
    result = review_pack(good_pack(title=""))
    assert result.verdict is ReviewVerdict.FAIL
    assert "no_title" in codes(result)


def test_too_few_sections_fails() -> None:
    pack = good_pack()
    pack["sections"] = pack["sections"][:1]
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "too_few_sections" in codes(result)


def test_thin_section_fails() -> None:
    pack = good_pack()
    pack["sections"][0]["body"] = ["太短了。"]
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "thin_section" in codes(result)


def test_short_summary_fails() -> None:
    result = review_pack(good_pack(summary="太短"))
    assert result.verdict is ReviewVerdict.FAIL
    assert "summary_too_short" in codes(result)


def test_no_source_fails() -> None:
    result = review_pack(good_pack(sources=[]))
    assert result.verdict is ReviewVerdict.FAIL
    assert "no_source" in codes(result)


def test_global_only_source_fails() -> None:
    """全是国外站点的来源：读者在国内点不开，判不通过。"""
    pack = good_pack(
        sources=[
            {
                "title": "Microsoft Word 帮助和学习",
                "publisher": "Microsoft Support",
                "url": "https://support.microsoft.com/zh-cn/word",
                "origin": "global",
            }
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "no_cn_source" in codes(result)


def test_invalid_url_fails() -> None:
    pack = good_pack(
        sources=[{"title": "来源", "publisher": "某站", "url": "not-a-url"}]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "bad_url" in codes(result)


def test_cn_source_alongside_global_passes() -> None:
    """国内来源在前、国外来源作补充：这是正常形态，直接放行。

    之前这里会对每条国外来源报一次警，结果整库一半的包都标成「有提醒」，
    真正该看的信号反而被淹了——所以规则改成只看「第一条是不是国外站点」。
    """
    pack = good_pack(
        sources=[
            {
                "title": "中华人民共和国劳动合同法",
                "publisher": "中国人大网",
                "url": "https://www.npc.gov.cn/x.html",
                "origin": "cn",
            },
            {
                "title": "Microsoft Word 帮助和学习",
                "publisher": "Microsoft Support",
                "url": "https://support.microsoft.com/zh-cn/word",
                "origin": "global",
            },
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.PASS, result.summary()
    assert result.passed


def test_global_source_first_warns_but_passes() -> None:
    """国外来源排在第一位：提醒但不拦——它只是顺序不对，不是内容有问题。"""
    pack = good_pack(
        sources=[
            {
                "title": "Microsoft Word 帮助和学习",
                "publisher": "Microsoft Support",
                "url": "https://support.microsoft.com/zh-cn/word",
                "origin": "global",
            },
            {
                "title": "中华人民共和国劳动合同法",
                "publisher": "中国人大网",
                "url": "https://www.npc.gov.cn/x.html",
                "origin": "cn",
            },
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.WARN
    assert result.passed
    assert "global_first_source" in codes(result)


def test_insecure_source_fails() -> None:
    """http 明文链接：浏览器会直接拦掉，读者点「参考来源」只看到加载失败。

    这条是实拍撞出来的真问题——Edge / Chrome 默认开启「始终使用安全连接」，
    http:// 页面直接 ERR_BLOCKED_BY_CLIENT。所以它算硬伤，不是提醒。
    """
    pack = good_pack(
        sources=[
            {
                "title": "中华人民共和国劳动合同法",
                "publisher": "中国人大网",
                "url": "http://www.npc.gov.cn/x.html",
                "origin": "cn",
            }
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "insecure_source" in codes(result)


def test_mislabeled_global_source_fails() -> None:
    """把国外站点标成「国内可访问」：这是骗读者，直接判不通过。"""
    pack = good_pack(
        sources=[
            {
                "title": "Microsoft Word 帮助和学习",
                "publisher": "Microsoft Support",
                "url": "https://support.microsoft.com/zh-cn/word",
                "origin": "cn",
            }
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "mislabeled_source" in codes(result)


def test_cn_source_recognized_without_cn_suffix() -> None:
    """域名不是 .cn，但确实是国内站点：不能因为后缀就误判成国外。

    browser.qq.com、www.cnki.net 这类地址按后缀判断会被当成国外站，
    读者明明能打开却被标上「可能打不开」，久而久之就不信这个标记了。
    """
    pack = good_pack(
        sources=[
            {
                "title": "QQ 浏览器 PDF 工具帮助",
                "publisher": "腾讯",
                "url": "https://browser.qq.com/",
                "origin": "cn",
            }
        ]
    )
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.PASS, result.summary()
    assert "no_cn_source" not in codes(result)


def test_placeholder_fails() -> None:
    pack = good_pack()
    pack["sections"][0]["body"][0] = "TODO 这里还没写完。"
    result = review_pack(pack)
    assert result.verdict is ReviewVerdict.FAIL
    assert "placeholder" in codes(result)


def test_no_resource_fails() -> None:
    result = review_pack(good_pack(resources=[]))
    assert result.verdict is ReviewVerdict.FAIL
    assert "no_resource" in codes(result)


def test_duplicate_title_against_existing_fails() -> None:
    result = review_pack(good_pack(), existing=[good_pack()])
    assert result.verdict is ReviewVerdict.FAIL
    assert "duplicate_title" in codes(result)


def test_duplicate_content_against_existing_fails() -> None:
    """标题改了但正文照抄：也算重复灌入。"""
    other = good_pack(title="另一个标题但内容一样")
    result = review_pack(good_pack(), existing=[other])
    assert result.verdict is ReviewVerdict.FAIL
    assert "duplicate_content" in codes(result)


def test_review_all_detects_intra_batch_duplicates() -> None:
    """一批里互相抄：第二个要判不通过。"""
    results = review_all([good_pack(), good_pack(title="换了个标题但内容照抄")])
    assert results[0].verdict is ReviewVerdict.PASS
    assert results[1].verdict is ReviewVerdict.FAIL


def test_review_all_skips_failed_pack_from_accepted() -> None:
    """不通过的不该进「已接受」名单，否则后面的查重会拿废料当基准。"""
    broken = good_pack(sources=[])
    results = review_all([broken, good_pack(title="正常的一份", summary="这份内容足够了，够长可以通过摘要下限的检查。" * 2)])
    assert results[0].verdict is ReviewVerdict.FAIL
    assert results[1].verdict is ReviewVerdict.PASS


@pytest.mark.parametrize("field", ["summary", "tags", "resources"])
def test_soft_issues_do_not_block(field: str) -> None:
    """标签少、摘要偏长这类是可接受瑕疵，不该拦下入库。"""
    pack = good_pack()
    if field == "tags":
        pack["tags"] = ["合同"]
    elif field == "summary":
        pack["summary"] = "很长" * 200
    else:
        pack["resources"] = []
        pack["resources"].append(
            {"name": "有名字", "filename": "a.md", "description": "d", "content": "有内容"}
        )
    result = review_pack(pack)
    assert result.passed, result.summary()


def test_review_batch_caches_by_content(monkeypatch: pytest.MonkeyPatch) -> None:
    """同一批内容审两次只算一次：刷新页面不该让后端重做整库两两查重。"""
    import app.services.knowledge_review as module

    calls = {"n": 0}
    real = module.review_all

    def counted(packs):
        calls["n"] += 1
        return real(packs)

    monkeypatch.setattr(module, "review_all", counted)
    module._REVIEW_CACHE.clear()
    try:
        first = module.review_batch([good_pack()])
        second = module.review_batch([good_pack()])
    finally:
        module._REVIEW_CACHE.clear()

    assert calls["n"] == 1
    assert first == second
    assert first["total"] == 1
    assert first["passed"] == 1


def test_length_gap_never_counts_as_duplicate() -> None:
    """篇幅差到 2 倍以上时重合度上限就到不了 55%，剪枝跳过不会漏判。

    注意填充必须用**互不相同的字**：重复同一段话不会让 bigram 集合变大，
    那样的「加长版」算出来仍是 93% 重合，和真人抄稿子的情况一致。
    """
    filler = "".join(chr(0x4E00 + (index % 2000)) for index in range(4000))
    longer = good_pack(title="加长版")
    longer["sections"] = [dict(section) for section in longer["sections"]]
    longer["sections"][0]["body"] = list(longer["sections"][0]["body"]) + [filler]

    result = review_pack(good_pack(title="短版"), existing=[longer])
    assert "duplicate_content" not in codes(result)
