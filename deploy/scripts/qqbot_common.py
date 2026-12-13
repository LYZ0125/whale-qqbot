#!/usr/bin/env python3
"""鲸鲸 QQ 机器人维护脚本公共函数库。"""
import json
import sqlite3
import time
import urllib.request

DB = "/opt/qqbot/astrbot/data/data_v4.db"
ONE_BOT_TOKEN = "REPLACE_WITH_YOUR_ONEBOT_TOKEN"
ONE_BOT_API = "http://127.0.0.1:3000/send_private_msg"
DEEPSEEK_KEY = "sk-REPLACE_WITH_YOUR_DEEPSEEK_KEY"
DEEPSEEK_API = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-flash"

# deepseek-flash off-peak 价格（USD / 1M tokens）
PRICE_CACHE_HIT = 0.003
PRICE_CACHE_MISS = 0.15
PRICE_OUTPUT = 0.6
CNY_PER_USD = 7.2

PLATFORM_ID = "0d5a2406ec6c4c40bf760b6313e80ab9"
DAD_QQ = "YOUR_OWNER_QQ"
SISTER_QQ = "YOUR_SISTER_QQ"


def send_private(user_id, text):
    """通过 SnowLuma OneBot HTTP 发私聊消息。"""
    payload = {
        "user_id": str(user_id),
        "message": [{"type": "text", "data": {"text": text}}],
    }
    req = urllib.request.Request(
        ONE_BOT_API,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {ONE_BOT_TOKEN}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def deepseek_chat(prompt, max_tokens=800, temperature=0.3):
    """调用 DeepSeek 对话模型。"""
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        DEEPSEEK_API,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {DEEPSEEK_KEY}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def read_conversation_turns(qq_number):
    """读取某个 QQ 号的会话，返回 [(speaker, text), ...]。speaker 为 '用户'/'鲸鲸'。"""
    umo = f"{PLATFORM_ID}:FriendMessage:{qq_number}"
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cur = con.cursor()
    row = cur.execute("SELECT content FROM conversations WHERE user_id=?", (umo,)).fetchone()
    con.close()
    if not row or not row[0]:
        return []
    try:
        msgs = json.loads(row[0])
    except Exception:
        return []
    turns = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        parts = m.get("content", [])
        if not isinstance(parts, list):
            continue
        texts = []
        for p in parts:
            if isinstance(p, dict) and p.get("type") == "text":
                t = (p.get("text") or "").strip()
                if t and "<system_reminder>" not in t:
                    texts.append(t)
        if texts:
            turns.append(("用户" if role == "user" else "鲸鲸", " ".join(texts)))
    return turns


def compute_weekly_cost(days=7):
    """统计最近 N 天 Token 用量与花费（按 off-peak 价估算）。"""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cur = con.cursor()
    since = time.time() - days * 86400
    row = cur.execute(
        "SELECT COALESCE(SUM(token_input_other),0), COALESCE(SUM(token_input_cached),0), "
        "COALESCE(SUM(token_output),0), COUNT(*) FROM provider_stats WHERE start_time >= ?",
        (since,),
    ).fetchone()
    con.close()
    miss, hit, out, calls = (int(x) for x in row)
    usd = (miss * PRICE_CACHE_MISS + hit * PRICE_CACHE_HIT + out * PRICE_OUTPUT) / 1_000_000
    cny = usd * CNY_PER_USD
    return {
        "calls": calls,
        "input_miss": miss,
        "input_hit": hit,
        "output": out,
        "usd": usd,
        "cny": cny,
    }
