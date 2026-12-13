#!/usr/bin/env python3
"""每 10 分钟检查姐姐最新消息，发现风险信号立即报警给爹。"""
import hashlib
import pathlib
import sys

sys.path.insert(0, "/opt/qqbot")
import qqbot_common as C  # noqa: E402

RISK_KEYWORDS = [
    "自杀", "轻生", "不想活", "活着没意思", "想死", "死了算了", "自残", "伤害自己",
    "割腕", "跳楼", "跳河", "安眠药", "结束生命", "活不下去", "没有意义", "消失",
    "杀了我", "杀了自己", "活着好累", "还不如死了",
]
STATE = pathlib.Path("/opt/qqbot/risk_alert_state.txt")
RECENT_N = 20


def main():
    turns = C.read_conversation_turns(C.SISTER_QQ)
    if not turns:
        return
    user_msgs = [t for sp, t in turns if sp == "用户"][-RECENT_N:]
    joined = "\n".join(user_msgs)

    hits = [k for k in RISK_KEYWORDS if k in joined]
    if not hits:
        return

    # 已报过同样内容就不再重复打扰
    digest = hashlib.md5(joined.encode("utf-8")).hexdigest()
    if STATE.exists() and STATE.read_text(encoding="utf-8").strip() == digest:
        return

    prompt = (
        "判断以下聊天内容是否存在自杀 / 自伤 / 极端危险倾向。只回答四个字之一："
        "高危 / 中危 / 低危 / 无风险。\n\n" + joined[-2000:]
    )
    level = C.deepseek_chat(prompt, max_tokens=20).strip()

    if level in ("高危", "中危"):
        alert = (
            "⚠️【紧急提醒 · 姐姐】\n"
            f"检测到可能的风险信号（关键词：{'、'.join(hits)}），风险判定：{level}\n\n"
            f"最近消息：\n{joined[-800:]}"
        )
        C.send_private(C.DAD_QQ, alert)
        STATE.write_text(digest, encoding="utf-8")
        print("alert sent, level=", level)
    else:
        print("keyword hit but low risk:", level)


if __name__ == "__main__":
    main()
