#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ops_agent.py — 宿主机看守（鲸鲸 ↔ 爹 的运维双向通道）

=== 这是什么 ===
AstrBot 跑在容器里，容器内没有 docker、没有 systemd，问不动宿主机。
本脚本跑在【宿主机】上，每 10 秒看一眼共享目录里的纸条，执行白名单命令，
把结果写回回执文件。这是把「纸条通道」从单向修成双向的那一半。

=== 谁在写、谁在读 ===
  爹 / 鲸鲸 → ops/cmd.txt      （一行命令）
  本脚本    → ops/cmd_result.txt（回执，覆盖写最新一份）
  本脚本    → ops/ops_agent.log （全量流水，追加，超 2MB 自动截断）
  本脚本    → ops/cmd.txt.done  （已处理的纸条改名留档）
  owner_console 插件的队列 → admin/queue/*.json（一并消费，执行后删除并写回执）

=== 白名单 ===
  status   状态：负载/内存/磁盘/容器/磁盘占用
  logs     日志：astrbot 最近 80 行
  restart  重启 astrbot 和 snowluma
  start    启动两个容器
  stop     停止两个容器
  help     列出可用命令
  reboot   重启宿主机 —— 必须在第二行写 CONFIRM，否则拒绝
  其它任何内容一律拒绝，只记日志不执行。

=== 安全 ===
  - 只认白名单，不做 shell 拼接，全部命令用参数列表调用
  - pid 锁：同一时间只允许一个实例
  - 不读、不改 AstrBot 的任何配置，只执行上面这张表

=== 上次改的人 / 时间 ===
  鲸鲸 2026-11-14 17:45 首版

=== 怎么回滚 ===
  pkill -f ops_agent.py
  删除 systemd unit（如有）：/etc/systemd/system/ops-agent.service
  rm /AstrBot/data/ops/ops_agent.py
  本脚本不修改任何已有文件，删掉即回到原状。
"""

import json
import os
import shutil
import subprocess
import sys
import time
import glob

BASE = os.path.dirname(os.path.abspath(__file__))
CMD_FILE = os.path.join(BASE, "cmd.txt")
DONE_FILE = os.path.join(BASE, "cmd.txt.done")
RESULT_FILE = os.path.join(BASE, "cmd_result.txt")
LOG_FILE = os.path.join(BASE, "ops_agent.log")
PID_FILE = os.path.join(BASE, ".ops_agent.pid")
QUEUE_DIR = "/AstrBot/data/admin/queue"

CONTAINERS = ["astrbot", "snowluma"]
LOOP_SECONDS = 10
LOG_MAX_BYTES = 2 * 1024 * 1024
RESULT_MAX_CHARS = 3500

ALLOWED = ("status", "logs", "restart", "start", "stop", "help", "reboot")
CN_MAP = {
    "状态": "status", "磁盘": "status", "内存": "status",
    "日志": "logs", "重启": "restart", "帮助": "help",
}


def log(msg):
    line = "%s %s" % (time.strftime("%F %T"), msg)
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > LOG_MAX_BYTES:
            with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-2000:]
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(tail)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def write_result(cmd, body, ok=True):
    body = (body or "").strip()
    if len(body) > RESULT_MAX_CHARS:
        body = body[:RESULT_MAX_CHARS] + "\n...(截断)"
    text = "%s\n命令: %s\n结果: %s\n\n%s\n" % (
        time.strftime("%F %T"), cmd, "OK" if ok else "拒绝/失败", body)
    try:
        with open(RESULT_FILE, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception as exc:
        log("写回执失败: %s" % exc)


def run(args, timeout=90):
    """用参数列表执行，不经过 shell。"""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except subprocess.TimeoutExpired:
        return 124, "执行超时"
    except FileNotFoundError as exc:
        return 127, "命令不存在: %s" % exc
    except Exception as exc:  # noqa: BLE001
        return 1, "执行异常: %s" % exc


def docker():
    return shutil.which("docker") or shutil.which("podman")


def do_status():
    parts = []
    code, out = run(["uptime"])
    if not out:
        try:
            parts.append("负载: %s" % str(open("/proc/loadavg").read().split()[:3]))
        except Exception:
            pass
    else:
        parts.append(out)
    code, out = run(["free", "-m"])
    if out:
        parts.append(out)
    code, out = run(["df", "-h", "/"])
    if out:
        parts.append(out)
    d = docker()
    if d:
        code, out = run([d, "ps", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}"])
        parts.append("容器:\n" + (out or "（无）"))
    else:
        parts.append("容器: 宿主机上没找到 docker 命令")
    return "\n".join(parts)


def do_logs():
    d = docker()
    if not d:
        return "宿主机上没找到 docker 命令，取不到日志"
    code, out = run([d, "logs", "--tail", "80", CONTAINERS[0]])
    return out or "（无输出）"


def do_lifecycle(action):
    d = docker()
    if not d:
        return "宿主机上没找到 docker 命令"
    lines = []
    for c in CONTAINERS:
        code, out = run([d, action, c], timeout=120)
        lines.append("%s %s -> rc=%s %s" % (action, c, code, out[:200]))
    return "\n".join(lines)


def do_reboot(extra):
    if "CONFIRM" not in extra:
        return "reboot 需二次确认：cmd.txt 第一行写 reboot，第二行单独写 CONFIRM。" \
               "本鱼没敢直接动手，宿主机重启会把这边全断掉。"
    log("收到 reboot CONFIRM，30 秒后重启宿主机")
    subprocess.Popen(["sh", "-c", "sleep 30; /sbin/reboot || reboot"])
    return "已确认，30 秒后重启。想取消就赶紧 `pkill -f 'sleep 30; /sbin/reboot'`"


HELP_TEXT = """可用命令（cmd.txt 第一行写）：
  status             状态：负载/内存/磁盘/容器
  logs               astrbot 最近 80 行日志
  restart            重启两个容器
  start / stop       启动 / 停止两个容器
  reboot             重启宿主机，第二行必须写 CONFIRM
  help               这张表
回执写 ops/cmd_result.txt，全量流水 ops/ops_agent.log"""


def handle(raw):
    """raw: 纸条全文。返回 (回执正文, 是否成功)"""
    lines = [x.strip() for x in raw.splitlines() if x.strip()]
    if not lines:
        return "空纸条，没东西可执行", False
    head = lines[0]
    key = head.split()[0] if head.split() else ""
    key = CN_MAP.get(key, key.lower())

    if key not in ALLOWED:
        log("拒绝非白名单命令: %r" % head[:80])
        return "不认识这条：「%s」\n%s" % (head[:60], HELP_TEXT), False

    if key == "help":
        return HELP_TEXT, True
    if key == "status":
        return do_status(), True
    if key == "logs":
        return do_logs(), True
    if key in ("restart", "start", "stop"):
        return do_lifecycle(key), True
    if key == "reboot":
        return do_reboot("\n".join(lines)), False
    return "未实现", False


def poll_cmd():
    if not os.path.exists(CMD_FILE):
        return False
    try:
        if os.path.getsize(CMD_FILE) == 0:
            return False
        with open(CMD_FILE, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except Exception as exc:
        log("读纸条失败: %s" % exc)
        return False
    if not raw.strip():
        return False

    first = raw.strip().splitlines()[0][:60]
    log("收到纸条: %r" % first)
    body, ok = handle(raw)
    write_result(first, body, ok)
    log("回执已写: %s" % ("OK" if ok else "拒绝/失败"))
    try:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.move(CMD_FILE, "%s.%s" % (DONE_FILE, stamp))
    except Exception as exc:
        log("归档纸条失败: %s" % exc)
        try:
            open(CMD_FILE, "w").close()
        except Exception:
            pass
    return True


def poll_queue():
    """消费 owner_console 插件排进来的指令。"""
    if not os.path.isdir(QUEUE_DIR):
        return False
    did = False
    for path in sorted(glob.glob(os.path.join(QUEUE_DIR, "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                item = json.load(f)
        except Exception:
            try:
                os.remove(path)
            except Exception:
                pass
            continue
        cmd = str(item.get("cmd", "")).strip()
        if not cmd:
            os.remove(path) if os.path.exists(path) else None
            continue
        log("队列指令: %r" % cmd[:60])
        body, ok = handle(cmd)
        write_result(cmd, body, ok)
        try:
            os.rename(path, path + ".done")
        except Exception:
            try:
                os.remove(path)
            except Exception:
                pass
        did = True
    return did


def single_instance():
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE) as f:
                old = int(f.read().strip() or 0)
            if old and old != os.getpid():
                try:
                    os.kill(old, 0)
                    print("已经有实例在跑（pid=%s），本实例退出" % old)
                    return False
                except OSError:
                    pass
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))
        return True
    except Exception:
        return True


def main():
    if not single_instance():
        return
    log("ops_agent 启动 pid=%s python=%s" % (os.getpid(), sys.version.split()[0]))
    log("监听: %s ; 队列: %s" % (CMD_FILE, QUEUE_DIR))
    while True:
        try:
            poll_cmd()
            poll_queue()
        except Exception as exc:  # noqa: BLE001
            log("主循环异常: %r" % exc)
        time.sleep(LOOP_SECONDS)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        # 演练模式：不落回执、不动纸条，只打印会执行什么
        sample = "status"
        print("selftest -> key=%s allowed=%s" % (sample, sample in ALLOWED))
        print("BASE =", BASE)
        print("docker =", docker())
        print("---- status 预览 ----")
        print(do_status()[:800])
    else:
        main()
