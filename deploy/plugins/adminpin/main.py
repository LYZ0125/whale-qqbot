import asyncio
import hashlib
import hmac
import json
import os
import time

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(PLUGIN_DIR, "config.json")
STATE_FILE = os.path.join(PLUGIN_DIR, "elevations.json")

DEFAULT_TTL = 600  # 默认 10 分钟


class Main(star.Star):
    def __init__(self, context: star.Context, config: dict | None = None):
        super().__init__(context)
        self._cfg = {"pin_sha256": "", "ttl_seconds": DEFAULT_TTL}
        if isinstance(config, dict):
            if config.get("pin_sha256"):
                self._cfg["pin_sha256"] = str(config["pin_sha256"])
            if config.get("ttl_seconds"):
                self._cfg["ttl_seconds"] = int(config["ttl_seconds"])
        self._load_config()
        self._timers: dict[str, asyncio.Task] = {}

    # ---- 配置读写 ----
    def _load_config(self):
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("pin_sha256"):
                self._cfg["pin_sha256"] = str(cfg["pin_sha256"])
            if cfg.get("ttl_seconds"):
                self._cfg["ttl_seconds"] = int(cfg["ttl_seconds"])
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.error(f"[adminpin] 读取 config.json 失败: {e}")

    def _save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self._cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[adminpin] 写入 config.json 失败: {e}")

    # ---- 提权状态读写 ----
    def _read_state(self):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write_state(self, state):
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[adminpin] 写入 elevations.json 失败: {e}")

    def _exp_of(self, item):
        """兼容旧格式（float）与新格式（dict）。"""
        if isinstance(item, dict):
            item = item.get("exp")
        try:
            return float(item)
        except (TypeError, ValueError):
            return None

    def _is_elevated(self, sender_id):
        if not sender_id:
            return False
        state = self._read_state()
        item = state.get(sender_id)
        if item is None:
            return False
        exp = self._exp_of(item)
        if exp is None or exp < time.time():
            del state[sender_id]
            self._write_state(state)
            return False
        return True

    def _grant(self, sender_id, umo=None):
        ttl = int(self._cfg.get("ttl_seconds", DEFAULT_TTL))
        state = self._read_state()
        state[sender_id] = {"exp": time.time() + ttl, "umo": umo}
        self._write_state(state)
        self._schedule_notify(sender_id, ttl, umo)
        return ttl

    def _schedule_notify(self, sender_id, ttl, umo):
        old = self._timers.pop(sender_id, None)
        if old and not old.done():
            old.cancel()
        if not umo:
            return
        self._timers[sender_id] = asyncio.create_task(self._notify_expiry(sender_id, ttl, umo))

    async def _notify_expiry(self, sender_id, ttl, umo):
        try:
            await asyncio.sleep(ttl)
        except asyncio.CancelledError:
            return
        # 期间若已续期则不再发提示
        if self._is_elevated(sender_id):
            return
        try:
            minutes = max(1, int(ttl) // 60)
            await self.context.send_message(
                umo, MessageChain([Plain(f"⏰ 管理员权限已到期（{minutes} 分钟限额），已自动退回普通用户。")])
            )
        except Exception as e:
            logger.error(f"[adminpin] 到期提示发送失败: {e}")

    def _verify_pin(self, pin):
        expected = self._cfg.get("pin_sha256", "")
        if not expected:
            return False
        given = hashlib.sha256((pin or "").encode("utf-8")).hexdigest()
        return hmac.compare_digest(given, expected)

    # ---- 命令 ----
    @filter.command("adminpin")
    async def adminpin(self, event: AstrMessageEvent, pin: str = ""):
        pin = (pin or "").strip()
        if not pin:
            event.set_result(event.plain_result("用法：/adminpin <PIN>"))
            event.stop_event()
            return
        if self._verify_pin(pin):
            ttl = self._grant(event.get_sender_id(), event.unified_msg_origin)
            event.role = "admin"
            event.set_result(event.plain_result(
                f"✅ PIN 校验通过，{event.get_sender_id()} 已获得管理员权限，有效期 {ttl // 60} 分钟，到期会自动提醒。"
            ))
        else:
            event.set_result(event.plain_result("❌ PIN 错误，授权失败。"))
        event.stop_event()

    @filter.command("setadminpin")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def setadminpin(self, event: AstrMessageEvent, pin: str = ""):
        pin = (pin or "").strip()
        if not pin:
            event.set_result(event.plain_result("用法：/setadminpin <新PIN>"))
            event.stop_event()
            return
        self._cfg["pin_sha256"] = hashlib.sha256(pin.encode("utf-8")).hexdigest()
        self._save_config()
        event.set_result(event.plain_result("✅ 管理员 PIN 已更新。"))
        event.stop_event()

    # ---- 被动提权：在 agent 调用工具前把 event.role 设为 admin ----
    @filter.event_message_type(filter.EventMessageType.ALL)
    async def elevate(self, event: AstrMessageEvent):
        if self._is_elevated(event.get_sender_id()):
            event.role = "admin"
