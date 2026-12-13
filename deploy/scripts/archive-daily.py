#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小院记录 · 每日归档
每天 02:50 跑一次（早于 03:00 的会话重置），把当天原话与记忆增量落到 archive.db。
"""
import sqlite3, os, json, time, datetime, gzip

SRC_CONV = "/opt/qqbot/astrbot/data/data_v4.db"
SRC_LM = "/opt/qqbot/astrbot/data/plugin_data/astrbot_plugin_livingmemory/livingmemory.db"
SRC_WALL = "/opt/qqbot/astrbot/data/dynamic/wall.db"
DST_DIR = "/opt/qqbot/archive"
DST = os.path.join(DST_DIR, "archive.db")

def ensure_schema(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS conv_snapshots(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL,
        conv_id TEXT,
        user_id TEXT,
        updated_at TEXT,
        length INTEGER,
        content TEXT,
        captured_at TEXT,
        UNIQUE(day, conv_id)
    );
    CREATE TABLE IF NOT EXISTS lm_docs(
        doc_id TEXT PRIMARY KEY,
        created_at TEXT,
        text TEXT,
        first_seen_day TEXT
    );
    CREATE TABLE IF NOT EXISTS wall_posts(
        post_id TEXT PRIMARY KEY,
        author TEXT,
        content TEXT,
        created_at TEXT
    );
    CREATE TABLE IF NOT EXISTS runs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT, ts TEXT, conv_rows INTEGER, lm_new INTEGER, wall_new INTEGER, note TEXT
    );
    """)

def main():
    os.makedirs(DST_DIR, exist_ok=True)
    now = datetime.datetime.now()
    day = now.strftime("%Y-%m-%d")
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DST)
    ensure_schema(con)

    conv_rows = 0
    if os.path.exists(SRC_CONV):
        src = sqlite3.connect("file:%s?mode=ro" % SRC_CONV, uri=True)
        try:
            rows = src.execute(
                "select conversation_id, user_id, updated_at, length(content), content from conversations"
            ).fetchall()
        except Exception:
            rows = []
        for conv_id, user_id, upd, ln, content in rows:
            con.execute(
                "INSERT OR REPLACE INTO conv_snapshots(day, conv_id, user_id, updated_at, length, content, captured_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (day, conv_id, str(user_id), str(upd), ln, content, stamp),
            )
            conv_rows += 1
        src.close()

    lm_new = 0
    if os.path.exists(SRC_LM):
        src = sqlite3.connect("file:%s?mode=ro" % SRC_LM, uri=True)
        try:
            docs = src.execute("select doc_id, created_at, text from documents").fetchall()
        except Exception:
            docs = []
        for doc_id, created_at, text in docs:
            cur = con.execute(
                "INSERT OR IGNORE INTO lm_docs(doc_id, created_at, text, first_seen_day) VALUES(?,?,?,?)",
                (doc_id, str(created_at), text, day),
            )
            lm_new += cur.rowcount
        src.close()

    wall_new = 0
    if os.path.exists(SRC_WALL):
        src = sqlite3.connect("file:%s?mode=ro" % SRC_WALL, uri=True)
        try:
            posts = src.execute("select * from posts").fetchall()
            names = [d[0] for d in src.execute("select * from posts").description]
        except Exception:
            posts, names = [], []
        for row in posts:
            d = dict(zip(names, row))
            pid = str(d.get("id") or d.get("post_id") or "")
            cur = con.execute(
                "INSERT OR IGNORE INTO wall_posts(post_id, author, content, created_at) VALUES(?,?,?,?)",
                (pid, str(d.get("author") or d.get("user_id") or ""), str(d.get("content") or ""), str(d.get("created_at") or d.get("time") or "")),
            )
            wall_new += cur.rowcount
        src.close()

    con.execute(
        "INSERT INTO runs(day, ts, conv_rows, lm_new, wall_new, note) VALUES(?,?,?,?,?,?)",
        (day, stamp, conv_rows, lm_new, wall_new, "ok"),
    )
    con.commit()
    con.close()

    # 顺手打个当天快照（gzip），方便回滚
    try:
        with gzip.open(os.path.join(DST_DIR, "snap-%s.json.gz" % day), "wt", encoding="utf-8") as f:
            json.dump({"day": day, "ts": stamp, "conv_rows": conv_rows, "lm_new": lm_new, "wall_new": wall_new}, f, ensure_ascii=False)
    except Exception:
        pass

    print("[archive] %s conv=%d lm_new=%d wall_new=%d" % (stamp, conv_rows, lm_new, wall_new))

if __name__ == "__main__":
    main()
