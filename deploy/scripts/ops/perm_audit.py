#!/usr/bin/env python3
"""perm_audit.py —— 工具调用与权限策略审计（只读，不修改任何现有程序）

用法:
    python3 /AstrBot/data/ops/perm_audit.py            # 默认统计最近 500 条工具调用
    python3 /AstrBot/data/ops/perm_audit.py 2000       # 指定条数

输出:
    /AstrBot/data/ops/perm_audit.log   追加一行一条记录
    终端打印摘要

作者: 鲸鲸  时间: 2026-11-06 21:0x
说明: 纯只读脚本，只解析 /AstrBot/data/logs/astrbot.log 和 cmd_config.json，
      不写配置、不发消息、不重启服务。删掉本文件即完全回滚。

改版记录:
  2026-11-11 21:34  鲸鲸  读 cmd_config.json 由 utf-8 改 utf-8-sig，
                    修掉长期存在的 Unexpected UTF-8 BOM，策略快照终于能正常解析。
                    改前备份: perm_audit.py.bak-20261111-213303（同目录）
  2026-11-11 21:37  鲸鲸  策略快照读失败时不再静默：返回值加 SNAPSHOT_FAILED 前缀，
                    写日志时加 ❌ 标记。防止再出现「退出码 0 但其实半瘫」的假健康。
                    正常路径输出与改前完全一致。
                    改前备份: perm_audit.py.bak-20261111-2137（同目录）
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

LOG = Path("/AstrBot/data/logs/astrbot.log")
CFG = Path("/AstrBot/data/cmd_config.json")
OUT = Path("/AstrBot/data/ops/perm_audit.log")

TS = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.\d+\]")
CALL = re.compile(r"使用工具：([A-Za-z0-9_]+)，参数：")
SENDER = re.compile(r"[^\s\[\]]*/(\d{9,12})")
UMO = re.compile(r":(?:FriendMessage|GroupMessage|EventMessage):(\d{9,12})")


def snapshot() -> dict:
    """读当前权限策略快照（不回显密钥）"""
    try:
        # 2026-11-11 21:34 鲸鲸改：utf-8 → utf-8-sig。
        # cmd_config.json 首行带 UTF-8 BOM，普通 utf-8 会在 char 0 抛
        # "Unexpected UTF-8 BOM (decode using utf-8-sig)"，导致策略快照长期只有 error 字段。
        # utf-8-sig 在没有 BOM 的文件上行为与 utf-8 完全一致，因此对系统零影响。
        # 回滚：把 encoding 改回 "utf-8"，或直接 cp perm_audit.py.bak-20261111-213303 覆盖本文件。
        cfg = json.loads(CFG.read_text(encoding="utf-8-sig"))
    except Exception as e:
        # 2026-11-11 21:37 鲸鲸加：异常不再静默。
        # 原因：此前只返回 {"error": ...}，混在几千行日志里毫不起眼，
        # BOM 那根刺从 11-06 上线静默到 11-11 才被翻出来，五天。
        # 现在带上 SNAPSHOT_FAILED 标记，写日志时还会加 ❌ 前缀，一眼能看见。
        # 只改展示，不影响任何读取/权限行为，也不会让脚本退出码变化。
        # 回滚：return {"error": str(e)}，或 cp perm_audit.py.bak-20261111-2137 覆盖。
        return {"error": "SNAPSHOT_FAILED: " + str(e)}
    ps = cfg.get("provider_settings", {})
    return {
        "runtime": ps.get("computer_use_runtime"),
        "require_admin": ps.get("computer_use_require_admin"),
        "member": ps.get("computer_use_local_permissions", {}).get("member"),
        "admin": ps.get("computer_use_local_permissions", {}).get("admin"),
    }


def scan(limit: int = 500) -> list:
    """从日志里抽工具调用记录"""
    if not LOG.exists():
        return []
    rows = []
    last_caller = ""
    with LOG.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            # 工具调用行本身不带发送者，先滚动记住最近的会话归属
            u = UMO.search(line)
            if u:
                last_caller = u.group(1)
            else:
                s = SENDER.search(line)
                if s and ("event_bus" in line or "Prepare to send" in line):
                    last_caller = s.group(1)
            m = CALL.search(line)
            if not m:
                continue
            t = TS.match(line)
            rows.append(
                {
                    "time": t.group(1) if t else "",
                    "tool": m.group(1),
                    "caller": last_caller,
                }
            )
    return rows[-limit:]


def main() -> None:
    limit = 500
    if len(sys.argv) > 1:
        try:
            limit = max(1, int(sys.argv[1]))
        except ValueError:
            pass
    rows = scan(limit)
    snap = snapshot()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    counts = {}
    for r in rows:
        counts[r["tool"]] = counts.get(r["tool"], 0) + 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", encoding="utf-8") as f:
        f.write(f"===== {now} 审计快照（最近 {limit} 条） =====\n")
        # 2026-11-11 21:37 鲸鲸改：策略快照读失败时前缀 ❌，让"假健康"在日志里自己跳出来。
        # 正常时输出与以前一字不差（仍是「策略: {...}」），只有失败才多一个标记。
        snap_line = json.dumps(snap, ensure_ascii=False)
        if "error" in snap:
            snap_line = "❌ " + snap_line
        f.write("策略: " + snap_line + "\n")
        f.write("工具计数: " + json.dumps(counts, ensure_ascii=False) + "\n")
        f.write("最近记录:\n")
        for r in rows[-30:]:
            f.write(f"  {r['time']}  {r['tool']}  caller={r['caller'] or '-'}\n")
        f.write("\n")

    print(f"[{now}] 扫描 {len(rows)} 条工具调用，写入 {OUT}")
    print("策略:", json.dumps(snap, ensure_ascii=False))
    print("计数:", json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
