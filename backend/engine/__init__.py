"""引擎层：确定性 mock 管线（pipeline）+ 可选真实模型适配（llm）+ 审批挂起（approvals）。

注意：本包 __init__ 不做聚合导入，避免 tools <-> engine 的循环依赖。
"""
