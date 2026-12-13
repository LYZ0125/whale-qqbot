#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
/AstrBot/data/ops/temp_autoclean.py  —— 公用目录定期清理

用途：清 /AstrBot/data/temp 下超过 N 天（默认 7 天）的一次性产物，
      避免 edge_tts 语音缓存、工具临时图无限堆积。

只删这些（白名单，其它一律不动）：
  - edge_tts_*.wav            历史 TTS 语音缓存
  - jing_check_*.*            TTS 自检音频
  - media_image_*.(jpg/png/webp/gif)  聊天临时图
  - tool_images/call_*.jpg    工具调用产生的临时图

绝对不碰：
  - *.md / *.txt（文档、人设草稿、采购清单、学习资料）
  - _archive/ 整个目录（旧人设归档，需人工决定）

用法：
  python3 temp_autoclean.py --dry-run   # 只打印，不删（演练）
  python3 temp_autoclean.py             # 真删
  python3 temp_autoclean.py --days 14   # 自定义天数

留痕：/AstrBot/data/ops/temp_autoclean.log（只追加）
安全：只改 /AstrBot/data/temp 下的文件，不读不写任何配置、不重启服务。
创建：2026-11-07 鲸鲸；原因：爹要求给 temp 挂每周自动清理。
回滚：删掉 cron 任务 + 删本脚本即可，无配置残留。
"""
import os
import sys
import fnmatch
import datetime

TEMP = "/AstrBot/data/temp"
LOG = "/AstrBot/data/ops/temp_autoclean.log"

WFILES = ["edge_tts_*.wav", "jing_check_*.*",
          "media_image_*.jpg", "media_image_*.png",
          "media_image_*.webp", "media_image_*.gif"]
WDIRS = {"tool_images": ["call_*.jpg", "call_*.png"]}


def match(name, pats):
    return any(fnmatch.fnmatch(name, p) for p in pats)


def main():
    dry = "--dry-run" in sys.argv
    days = 7
    if "--days" in sys.argv:
        try:
            days = int(sys.argv[sys.argv.index("--days") + 1])
        except Exception:
            pass

    now = datetime.datetime.now()
    cutoff = now - datetime.timedelta(days=days)
    hits = []

    for name in sorted(os.listdir(TEMP)):
        fp = os.path.join(TEMP, name)
        if os.path.isfile(fp) and match(name, WFILES):
            st = os.stat(fp)
            if datetime.datetime.fromtimestamp(st.st_mtime) < cutoff:
                hits.append((fp, st.st_size))
        elif os.path.isdir(fp) and name in WDIRS:
            for sub in sorted(os.listdir(fp)):
                sp = os.path.join(fp, sub)
                if os.path.isfile(sp) and match(sub, WDIRS[name]):
                    st = os.stat(sp)
                    if datetime.datetime.fromtimestamp(st.st_mtime) < cutoff:
                        hits.append((sp, st.st_size))

    total = sum(s for _, s in hits)
    print(f"{'[演练] ' if dry else ''}{now:%Y-%m-%d %H:%M} 阈值 {days} 天，命中 {len(hits)} 个，{total/1024/1024:.2f} MB")
    for fp, s in hits:
        print(f"  {s/1024:8.1f} KB  {fp}")

    if dry or not hits:
        if not dry:
            print("没有可清的文件，跳过留痕。")
        return

    ok = 0
    freed = 0
    for fp, s in hits:
        try:
            os.remove(fp)
            ok += 1
            freed += s
        except Exception as e:
            print("失败", fp, e)

    # 空的 tool_images 目录顺手收掉（只在真空了的时候）
    td = os.path.join(TEMP, "tool_images")
    if os.path.isdir(td) and not os.listdir(td):
        try:
            os.rmdir(td)
        except Exception:
            pass

    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"\n## {now:%Y-%m-%d %H:%M} 自动清理（阈值 {days} 天）\n")
        for fp, s in hits:
            f.write(f"  {fp}\t{s}\n")
        f.write(f"合计 {ok}/{len(hits)} 个，释放 {freed/1024/1024:.2f} MB\n")
    print(f"完成：删 {ok}/{len(hits)} 个，释放 {freed/1024/1024:.2f} MB，留痕 {LOG}")


if __name__ == "__main__":
    main()
