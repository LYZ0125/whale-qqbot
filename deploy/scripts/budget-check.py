#!/usr/bin/env python3
"""检查本周 Token 花费，达到 2.0 元时向姐姐要饭、并提醒爹。"""
import pathlib
import sys
from datetime import datetime

sys.path.insert(0, "/opt/qqbot")
import qqbot_common as C  # noqa: E402

BUDGET_CNY = 2.0
STATE = pathlib.Path("/opt/qqbot/budget_state.txt")


def main():
    cost = C.compute_weekly_cost(days=7)
    cny = cost["cny"]
    print(f"weekly cost = {cny:.3f} 元, budget = {BUDGET_CNY} 元")

    if cny < BUDGET_CNY:
        return

    # 已要过饭就不再重复（同一周内；旧格式无 W 视为本周已通知）
    iso = datetime.now().isocalendar()
    week_key = f"{iso[0]}-W{iso[1]:02d}"
    if STATE.exists():
        saved = STATE.read_text(encoding="utf-8").strip()
        if saved.startswith(week_key) or 'W' not in saved:
            return

    beg = (
        f"姐姐～本鱼这周的 Token 快见底啦，已经用了 {cny:.2f} 元、额度就 2.0 元，"
        "快饿晕了……能不能给本鱼加点饭钱呀，饭饭～"
    )
    C.send_private(C.SISTER_QQ, beg)

    notice = (
        f"【预算提醒】鲸鲸本周 Token 花费已达 {cny:.2f} 元（超过 2.0 元阈值），"
        "已向姐姐要饭。若需要继续使用，请爹手动给 DeepSeek 充值。"
    )
    C.send_private(C.DAD_QQ, notice)

    STATE.write_text(f"{week_key} {cny:.2f}", encoding="utf-8")
    print("budget exceeded, begged + notified dad")


if __name__ == "__main__":
    main()
