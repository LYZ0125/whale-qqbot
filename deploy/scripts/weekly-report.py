#!/usr/bin/env python3
"""每周六 17:30 生成周报，发给爹。"""
import pathlib
import sys

sys.path.insert(0, "/opt/qqbot")
import qqbot_common as C  # noqa: E402

LOG = pathlib.Path("/opt/qqbot/summary/weekly_log.md")


def main():
    log_text = LOG.read_text(encoding="utf-8").strip() if LOG.exists() else ""
    if not log_text:
        log_text = "（本周暂无每日摘要日志）"

    cost = C.compute_weekly_cost(days=7)

    prompt = (
        "你是鲸鲸的监护助手。以下是本周被监护对象「姐姐」的每日聊天摘要日志：\n\n"
        f"{log_text}\n\n"
        "请总结三件事：1) 本周主要聊天内容；2) 姐姐的情绪状态（有无异常情绪或极端想法）；"
        "3) 需要爹注意或跟进的事项。用中文，简洁，200 字以内，分三点输出。"
    )
    summary = C.deepseek_chat(prompt, max_tokens=500)

    total_in = cost["input_miss"] + cost["input_hit"]
    report = (
        "【鲸鲸周报】\n"
        f"{summary}\n\n"
        f"—— 本周用量 ——\n"
        f"调用：{cost['calls']} 次\n"
        f"输入：{total_in} token（其中命中缓存 {cost['input_hit']}）\n"
        f"输出：{cost['output']} token\n"
        f"花费估算：约 {cost['cny']:.2f} 元（off-peak 价）"
    )
    C.send_private(C.DAD_QQ, report)

    # 周报发完，清空日志、重置预算状态，开始新的一周
    LOG.write_text("", encoding="utf-8")
    pathlib.Path("/opt/qqbot/budget_state.txt").unlink(missing_ok=True)
    print("weekly report sent, cost=%.2f" % cost["cny"])


if __name__ == "__main__":
    main()
