"""对话意图的确定性底线判断。

模型可以理解自然语言，但是否把一句话写入项目事实必须先经过可测试的规则。
这里优先识别明确求助，避免把问题、假设或咨询请求误存为成果字段。
"""

from __future__ import annotations

import re


HELP_PATTERNS = (
    r"[?？]",
    r"(?:^|[，。；、\s])请问",
    r"(?:^|[，。；、\s])(?:我)?(?:不懂|不会|不清楚|不知道)",
    r"(?:^|[，。；、\s])(?:能不能|可以不可以|可不可以|可以帮我|请帮我|帮我)",
    r"(?:什么时候|何时|怎么|如何|为什么|为何|怎么办|是什么|什么意思)",
    r"(?:要不要|该不该|是否需要|是否应该|值不值得|有没有必要)",
    r"(?:请|帮我)(?:说明|分析|判断|建议|比较|列出|告诉)",
    r"(?:判断条件|办理条件|需要哪些|有哪些|需要什么|注意什么|风险是什么)",
)


def is_help_request(message: str) -> bool:
    """识别明确咨询或求助；字段修正指令仍作为项目事实处理。"""
    text = str(message).strip()
    if not text or re.search(r"第\s*\d+\s*项(?:改成|修改为|是)", text):
        return False
    return any(re.search(pattern, text) for pattern in HELP_PATTERNS)
