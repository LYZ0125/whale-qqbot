#!/usr/bin/env python3
"""QQ 掉线自动恢复看门狗（cron 每 5 分钟触发一次）。

在线判定：POST http://127.0.0.1:3000/get_login_info?access_token=... 返回有效 user_id。
掉线恢复：等 30s 复检排除瞬时抖动 → docker restart snowluma 触发自动登录 → 等 120s 再检。
连续 3 次重启仍掉线 → 判定会话过期需扫码，停止自动重启；距上次重启超 6 小时再试一次。
状态持久化到 /opt/qqbot/qq-watchdog.state；日志由 cron 重定向到 /opt/qqbot/qq-watchdog.log。
仅用标准库，无外部依赖。
"""
import json
import time
import subprocess
import urllib.request
import pathlib

API = "http://127.0.0.1:3000/get_login_info?access_token=REPLACE_WITH_YOUR_ONEBOT_TOKEN"
STATE = pathlib.Path("/opt/qqbot/qq-watchdog.state")
LOCK = pathlib.Path("/opt/qqbot/qq-watchdog.lock")
MAX_RESTARTS = 3
RETRY_AFTER = 6 * 3600  # 判定会话过期后，每 6 小时再试一次（应对 QQ 服务端临时踢线后恢复）


def log(msg):
    print("[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def acquire_lock():
    if LOCK.exists():
        try:
            if time.time() - LOCK.stat().st_mtime < 600:  # 10 分钟内视为仍在运行
                return False
        except Exception:
            pass
    try:
        LOCK.touch()
        return True
    except Exception:
        return True  # 拿不到锁也继续（最坏重复重启一次，无大碍）


def release_lock():
    try:
        LOCK.unlink()
    except Exception:
        pass


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"status": "unknown", "fail_count": 0, "last_restart": 0}


def save_state(st):
    try:
        STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def is_online():
    try:
        req = urllib.request.Request(API, data=b"{}", method="POST")
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("status") == "ok" and bool(data.get("data", {}).get("user_id"))
    except Exception:
        return False


def restart_snowluma():
    try:
        subprocess.run(["docker", "restart", "snowluma"], capture_output=True, timeout=180)
        return True
    except Exception as e:
        log("重启 snowluma 失败: %s" % e)
        return False


def main():
    if not acquire_lock():
        log("上一轮仍在运行，跳过本轮")
        return
    try:
        st = load_state()

        # 在线 → 重置失败计数
        if is_online():
            if st.get("status") != "online":
                log("QQ 在线（状态 %s → online，失败计数清零）" % st.get("status"))
            save_state({"status": "online", "fail_count": 0, "last_restart": st.get("last_restart", 0)})
            return

        # 掉线：等 30s 复检，排除瞬时抖动
        time.sleep(30)
        if is_online():
            log("首次检查掉线，30s 复检已恢复（瞬时抖动，未重启）")
            save_state({"status": "online", "fail_count": 0, "last_restart": st.get("last_restart", 0)})
            return

        # 确认掉线
        fail = st.get("fail_count", 0)
        last = st.get("last_restart", 0)

        if fail >= MAX_RESTARTS:
            if time.time() - last > RETRY_AFTER:
                log("距上次重启已超 6 小时，重置计数再试一次")
                fail = 0
            else:
                if st.get("status") != "expired":
                    log("连续 %d 次重启仍掉线，判定会话过期需扫码，停止自动重启" % fail)
                save_state({"status": "expired", "fail_count": fail, "last_restart": last})
                return

        fail += 1
        log("QQ 掉线，第 %d/%d 次重启 snowluma 触发自动登录" % (fail, MAX_RESTARTS))
        if restart_snowluma():
            time.sleep(120)  # 等 QQ 启动 + 自动登录
            if is_online():
                log("重启后 QQ 已恢复在线")
                save_state({"status": "online", "fail_count": 0, "last_restart": time.time()})
            else:
                log("重启后仍掉线（fail_count=%d）" % fail)
                save_state({"status": "offline", "fail_count": fail, "last_restart": time.time()})
        else:
            save_state({"status": "offline", "fail_count": fail, "last_restart": last})
    finally:
        release_lock()


if __name__ == "__main__":
    main()
