#!/usr/bin/env python3
"""每日摘要 + 重置 AstrBot 对话（必须在 astrbot 容器停止后运行）。

2026-11-28 修版：
- 兼容 content 为「字符串」或「[{type:text,text:...}]」两种存储格式
- 过滤噪音：system_reminder、CronJob 执行回执、"Output your last task result below."
- 没有真实聊天时：若会话已经膨胀，仍重置（保留旧摘要），避免无限增长
"""
import datetime
import json
import pathlib
import sqlite3
import sys
import urllib.request

DB = pathlib.Path("/opt/qqbot/astrbot/data/data_v4.db")
KEY = "sk-REPLACE_WITH_YOUR_DEEPSEEK_KEY"
MODEL = "deepseek-flash"
API = "https://api.deepseek.com/v1/chat/completions"
MAX_SUMMARY = 150
WEEKLY_LOG = pathlib.Path("/opt/qqbot/summary/weekly_log.md")
RESET_THRESHOLD = 8000  # 无真实聊天时，超过该字符数也重置

NOISE_KEYS = (
    "<system_reminder>",
    "[CronJob]",
    "Output your last task result below.",
    "[ScheduledTask]",
)


def _texts_of(m):
    """把一条消息里的纯文本都取出来（兼容字符串/列表两种格式）。"""
    content = m.get("content")
    out = []
    if isinstance(content, str):
        out.append(content)
    elif isinstance(content, list):
        for p in content:
            if isinstance(p, str):
                out.append(p)
            elif isinstance(p, dict):
                if p.get("type") == "text" or "text" in p:
                    t = p.get("text") or ""
                    if isinstance(t, str):
                        out.append(t)
    return out


def is_noise(text):
    return any(k in text for k in NOISE_KEYS)


def extract_turns(content_raw):
    if not content_raw:
        return []
    try:
        msgs = json.loads(content_raw)
    except Exception:
        return []
    if not isinstance(msgs, list):
        return []
    turns = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        for t in _texts_of(m):
            t = t.strip()
            if not t or is_noise(t):
                continue
            role = m.get("role", "")
            speaker = "用户" if role == "user" else "鲸鲸"
            turns.append(f"{speaker}: {t}")
    return turns


def old_summary(content_raw):
    try:
        msgs = json.loads(content_raw)
    except Exception:
        return ""
    for m in msgs or []:
        for t in _texts_of(m) if isinstance(m, dict) else []:
            if "【昨日对话摘要】" in t:
                return t.split("【昨日对话摘要】", 1)[1].replace("</system_reminder>", "").strip()
    return ""


def summarize(turns):
    if not turns:
        return ""
    transcript = "\n".join(turns)
    transcript = transcript[-12000:]
    prompt = (
        "请把下面这段 QQ 聊天记录总结成不超过 150 字的中文要点摘要，"
        "保留重要的人物、约定、事件和待办，只输出摘要正文，不要任何解释或前缀：\n\n"
        + transcript
    )
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 400,
        "temperature": 0.3,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = (data["choices"][0]["message"]["content"] or "").strip()
    return text[:MAX_SUMMARY]


def main():
    dry_run = "--dry-run" in sys.argv
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    rows = list(cur.execute(
        "SELECT inner_conversation_id, user_id, content FROM conversations"
    ))
    print(f"发现 {len(rows)} 个会话" + ("（dry-run，不写入）" if dry_run else ""))

    for r in rows:
        raw = r["content"]
        turns = extract_turns(raw)
        size = len(raw or "")
        print(f"- {r['user_id']}: 真实对话 {len(turns)} 条，会话 {size} 字符")

        summary = summarize(turns) if turns else ""
        if not summary:
            summary = old_summary(raw)
            if summary:
                print("  无新对话，沿用旧摘要")
            elif size > RESET_THRESHOLD:
                summary = "（本期无有效对话记录，仅做例行清理）"
                print("  无对话且会话膨胀，执行瘦身重置")
            else:
                print("  无内容，跳过")
                continue

        if dry_run:
            print(f"  [dry-run] 摘要：{summary}")
            continue

        if "YOUR_SISTER_QQ" in (r["user_id"] or "") and turns:
            WEEKLY_LOG.parent.mkdir(parents=True, exist_ok=True)
            date_str = datetime.datetime.now().strftime("%Y-%m-%d")
            with WEEKLY_LOG.open("a", encoding="utf-8") as f:
                f.write(f"\n## {date_str}\n{summary}\n")

        new_content = json.dumps(
            [{"role": "user", "content": [{"type": "text", "text": f"<system_reminder>【昨日对话摘要】{summary}</system_reminder>"}]}],
            ensure_ascii=False,
        )
        cur.execute(
            "UPDATE conversations SET content=?, token_usage=0 WHERE inner_conversation_id=?",
            (new_content, r["inner_conversation_id"]),
        )
        print(f"  已重置（{size} → {len(new_content)} 字符）：{summary}")

    if not dry_run:
        con.commit()
    con.close()
    print("全部完成")


if __name__ == "__main__":
    main()
