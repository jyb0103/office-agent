"""任务阶段的「人话」说法。

主对话在深度思考折叠时只露一行「第 2 步 / 共 3 步 · 正在核对结构」。
步骤名来自模型自己的计划（todos），阶段补的是「这一步此刻在做什么」——
两者一个回答「走到哪」，一个回答「正在干嘛」，所以阶段不能等于步骤名。

只做一次工具名到短句的映射：真实引擎手里只有工具调用，没有更细的语义；
不在后端编造更高级的描述，取不到就返回 None，前端退回最近一次工具动作。
"""

from __future__ import annotations

# 工具名 -> 阶段短句。键必须和 tools 注册名一致，未登记的工具不猜。
STAGE_LABELS: dict[str, str] = {
    "file.list": "正在清点素材",
    "file.read": "正在读取正文",
    "file.search": "正在检索原文",
    "file.delete": "正在整理产物",
    "doc.analyze_material": "正在核对结构",
    "doc.generate_report": "正在排版文档",
    "doc.format_thesis": "正在套论文版式",
    "doc.cnki_style_profile": "正在核对论文规范",
    "code.run_python": "正在运行脚本",
    "pdf.inspect": "正在检查 PDF",
    "image.inspect": "正在检查图片",
    "media.inspect": "正在检查素材",
    "media.edit_image": "正在处理图片",
    "media.edit_image_nl": "正在调整图片风格",
    "media.edit_image_ai": "正在重绘图片",
    "media.edit_video": "正在处理视频",
    "media.auto_edit_video": "正在剪辑视频",
    "media.render_video": "正在渲染视频",
    "media.create_video": "正在合成素材视频",
    "knowledge.search": "正在检索知识库",
    "knowledge.open": "正在核对知识库原文",
    "knowledge.find": "正在精确定位条款",
    "knowledge.retrieve": "正在核对知识库",
    "knowledge.verify": "正在核对引用",
    "skill.route": "正在选择技能",
    "skill.open": "正在读取技能步骤",
    "skill.catalog": "正在查看技能目录",
    "web.search": "正在检索公开网页",
    "web.fetch": "正在打开来源核对",
    "mcp.call": "正在调用外部工具",
}


def stage_label(tool: str | None) -> str | None:
    """把工具名翻成一句阶段说明；未登记返回 None，交给前端退回动作摘要。"""
    if not tool:
        return None
    return STAGE_LABELS.get(tool)
