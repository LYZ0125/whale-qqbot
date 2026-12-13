#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小院·记录 v2 导出：在 v1 基础上补 history(日历) / tags(词云) / title(每篇首句)"""
import sqlite3, os, json, re, datetime

LM = "/opt/qqbot/astrbot/data/plugin_data/astrbot_plugin_livingmemory/livingmemory.db"
WALL = "/opt/qqbot/astrbot/data/dynamic/wall.db"
QZ = "/opt/qqbot/astrbot/data/plugin_data/astrbot_plugin_qzone_ultra/posts.json"
ARCH = "/opt/qqbot/archive/archive.db"
OUT = "/opt/site-data"

PEOPLE = [
    {"key": "die", "uid": "YOUR_OWNER_QQ", "name": "爹", "alias": ["爹", "李先人"]},
    {"key": "jie", "uid": "YOUR_SISTER_QQ", "name": "姐姐", "alias": ["姐姐", "星星"]},
]

def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p, uri=True)

LIFE_WORDS = ["爹", "姐姐", "早安", "晚安", "吃饭", "早饭", "午饭", "晚饭", "睡", "学校", "考试", "上班",
              "做饭", "天气", "生日", "礼物", "散步", "电视", "电影", "游戏", "吵架", "生气", "哭", "笑",
              "猫", "狗", "花", "回家", "过年", "生病", "火锅", "奶茶", "搬家", "喜欢", "想"]
OPS_WORDS = ["适配器", "容器", "docker", "日志", "报错", "重启", "端口", "备份", "巡检", "cron", "插件",
             "数据库", "token", "API", "运维", "进程", "内存", "磁盘", "服务", "通道", "警报", "部署",
             "配置", "脚本", "缓存", "监控"]

def kind_of(text):
    t = text or ""
    life = sum(1 for w in LIFE_WORDS if w in t)
    ops = sum(1 for w in OPS_WORDS if w in t)
    return "ops" if (ops >= 3 and ops > life) else "life"

LIFE_KEYS = ["爹", "姐姐", "早安", "晚安", "吃饭", "早饭", "午饭", "晚饭", "睡", "午睡",
            "天气", "下雨", "冷", "热", "学校", "考试", "上班", "工作", "做饭", "菜",
            "水果", "猫", "狗", "花", "回家", "过年", "病", "医院", "生日", "礼物",
            "散步", "电视", "电影", "游戏", "吵", "生气", "哭", "笑", "喜欢", "想",
            "火锅", "奶茶", "搬家", "周末", "假期", "手机", "照片", "语音", "电话"]

def life_tags(docs):
    out = []
    for w in LIFE_KEYS:
        n = sum(1 for d in docs if (d.get("kind") or "life") == "life" and w in d["text"])
        if n:
            out.append({"v": w, "n": n})
    out.sort(key=lambda x: -x["n"])
    return out[:24]

def first_sentence(t):

    t = (t or "").strip()
    for sep in ("。", "！", "？", "\n"):
        i = t.find(sep)
        if 0 < i <= 30:
            return t[:i]
    return t[:26] + ("…" if len(t) > 26 else "")

def load_docs():
    rows = []
    if not os.path.exists(LM):
        return rows
    con = ro(LM)
    try:
        for doc_id, text, created in con.execute("select doc_id, text, created_at from documents"):
            txt = (text or "").strip().replace("本鱼的", "我的").replace("本鱼", "我")
            rows.append({"id": doc_id, "text": txt, "title": first_sentence(txt), "kind": kind_of(txt), "at": str(created)[:19]})
    finally:
        con.close()
    rows.sort(key=lambda r: r["at"])
    return rows

def load_atoms(limit=600):
    out = []
    if not os.path.exists(LM):
        return out
    con = ro(LM)
    try:
        for content, ents, imp, ets in con.execute(
            "select content, entities, importance, event_time from memory_atoms "
            "where content is not null order by coalesce(event_time,0) desc limit ?", (limit,)):
            try:
                e = json.loads(ents) if ents else []
            except Exception:
                e = []
            ts = ""
            if ets:
                try:
                    ts = datetime.datetime.fromtimestamp(float(ets)).strftime("%Y-%m-%d")
                except Exception:
                    ts = ""
            out.append({"text": (content or "").strip(), "tags": e[:6], "at": ts})
    finally:
        con.close()
    return out

def load_tags():
    if not os.path.exists(LM):
        return []
    con = ro(LM)
    try:
        rows = con.execute(
            "select node_value, count(*) c from graph_nodes "
            "where length(node_value) between 2 and 12 group by node_value order by c desc limit 40").fetchall()
        return [{"v": v, "n": c} for v, c in rows]
    except Exception:
        return []
    finally:
        con.close()

def load_moments():
    posts, qz = [], []
    if os.path.exists(WALL):
        con = ro(WALL)
        try:
            cols = [d[0] for d in con.execute("select * from posts limit 1").description]
            for row in con.execute("select * from posts order by id desc limit 200"):
                d = dict(zip(cols, row))
                posts.append({"author": d.get("author") or d.get("user_id") or "",
                              "text": (d.get("content") or "").strip(),
                              "at": str(d.get("created_at") or d.get("time") or "")[:19]})
        finally:
            con.close()
    if os.path.exists(QZ):
        try:
            raw = json.load(open(QZ, encoding="utf-8"))
            items = raw if isinstance(raw, list) else (raw.get("posts") or raw.get("items") or [])
            for it in items[-100:]:
                if isinstance(it, dict):
                    qz.append({"text": (it.get("content") or it.get("text") or "").strip(),
                               "at": str(it.get("time") or it.get("created_at") or "")[:19]})
        except Exception:
            pass
    return {"wall": posts, "qzone": qz}

def load_archive():
    st = {"days": [], "counts": {}}
    if os.path.exists(ARCH):
        con = ro(ARCH)
        try:
            for t in ("conv_snapshots", "lm_docs", "wall_posts"):
                try:
                    st["counts"][t] = con.execute("select count(*) from %s" % t).fetchone()[0]
                except Exception:
                    st["counts"][t] = 0
            st["days"] = [r[0] for r in con.execute("select distinct day from conv_snapshots order by day desc limit 90")]
        finally:
            con.close()
    return st

def build_people(docs):
    out = []
    for p in PEOPLE:
        hits, n = [], 0
        for d in docs:
            txt = d["text"]
            if not txt:
                continue
            for a in p["alias"]:
                if a and a in txt:
                    n += txt.count(a)
                    for sent in re.split(r"[。！？\n]", txt):
                        s = sent.strip()
                        if a in s and 10 <= len(s) <= 110:
                            hits.append({"at": d["at"][:10], "s": s})
                            break
                    break
        seen, uniq = set(), []
        for h in hits:
            k = h["s"][:30]
            if k in seen:
                continue
            seen.add(k)
            uniq.append(h)
        out.append({"key": p["key"], "name": p["name"], "uid": p["uid"], "mentions": n, "snippets": uniq[:12]})
    return out

def main():
    os.makedirs(OUT, exist_ok=True)
    docs = load_docs()
    atoms = load_atoms()
    tags = life_tags(docs)
    moments = load_moments()
    arch = load_archive()
    people = build_people(docs)

    hist = {}
    for d in docs:
        day = d["at"][:10]
        hist[day] = hist.get(day, 0) + 1
    history = [{"d": k, "n": v} for k, v in sorted(hist.items())]

    meta = {
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "docs": len(docs), "atoms": len(atoms),
        "wall": len(moments["wall"]), "qzone": len(moments["qzone"]),
        "range": [docs[0]["at"][:10] if docs else "", docs[-1]["at"][:10] if docs else ""],
        "days": len(history),
        "archive": arch,
        "tags": tags,
        "history": history,
    }

    def dump(name, obj):
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

    dump("docs.json", docs)
    dump("atoms.json", atoms)
    dump("people.json", people)
    dump("moments.json", moments)
    dump("meta.json", meta)
    print("[export2] docs=%d atoms=%d tags=%d days=%d" % (len(docs), len(atoms), len(tags), len(history)))

if __name__ == "__main__":
    main()
