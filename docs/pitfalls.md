# 踩坑手册

都是这台机器上真踩过的，按「症状 → 根因 → 解法」写。

---

## 1. 登录后整机卡死：swappiness = 0

**症状**：机器人扫码登录后几分钟，SSH 连上去没响应、`ping` 通、22 端口能连但拿不到 banner；`docker` 命令全部超时。重启能好，但下次登录又卡。

**根因**：`vm.swappiness = 0`。1.6G 内存的机器上，内核**拒绝使用 4G swap**，一有内存压力就进入直接回收（direct reclaim），大量进程进入 `D` 状态，整机假死。而 `sysctl` 有三处配置互相覆盖：

```bash
/etc/sysctl.conf
/etc/sysctl.d/99-bot2-tuning.conf
/etc/sysctl.d/99-sysctl.conf
```

**解法**：写一个最后加载的覆盖文件，值放开：

```ini
# /etc/sysctl.d/99-zz-swap.conf
vm.swappiness = 60
vm.vfs_cache_pressure = 150
vm.min_free_kbytes = 32768
```

**验证**：`sysctl vm.swappiness` → 60；登录后 `free -m` 应能看到 swap 真的被用上（不再是 0）。修复前后对比：登录后 load 从 15~29 降到 0.55。

---

## 2. QQ 掉线后「假死」8 天

**症状**：机器人进程都在、容器都在，但发消息不回、也发不出去。WebUI 正常。

**根因链**：
1. QQ 登录态被腾讯侧判失效，客户端弹「身份验证失败，请重新登录 (s20)」；
2. 看门狗按设计自动重启 SnowLuma 三次都救不回来，判定「需人工扫码」后进入 6 小时冷却；
3. 那段时间**没人看后台**，于是躺了 8 天。

**解法（三个层次）**：
- **扫码时务必勾「自动登录」**，多数重启可自恢复；
- 看门狗只负责「重启抢救」，不要指望它能解决扫码；
- 真正的兜底是**外部告警**：掉线超过 N 分钟就往你不依赖 QQ 的通道推一条（这次就是缺这一环）。

**排查命令**：

```bash
curl 'http://127.0.0.1:3000/get_login_info?access_token=xxx'   # 空 → 掉线
docker logs --since 24h snowluma 2>&1 | grep -i 'login\|relogin\|expired'
grep '适配器已连接' /opt/qqbot/astrbot/data/logs/astrbot.log | tail -3
```

---

## 3. 上下文越聊越贵：每日摘要必须「先停容器再改库」

**症状**：每天 03:00 的重置任务日志写「0 条对话」，会话却涨到 56 万字符。

**根因**：AstrBot 某版本把消息存成**纯字符串**，而摘要脚本只认 `[{type:"text"}]` 列表格式，于是永远匹配不到；另外重置时容器还在跑，内存里的会话会覆盖数据库。

**正确姿势**：

```
03:00  docker stop astrbot
       读取 data_v4.db 的 conversations
       压成 ≤200 字摘要（保留称呼/身份/偏好/约定）
       写回为一条 system_reminder
       docker start astrbot
```

摘要脚本要兼容两种 `content` 格式，并过滤掉 `[CronJob]`、`Output your last task result below.` 这类噪音，否则会把垃圾当对话存进去。

---

## 4. 装插件把机器人搞挂

**症状**：装了十几个插件后，机器人不回话、日志刷 `ConnectError`。

**根因**：
- 某个 TTS 插件默认连 `http://127.0.0.1:11434`（Ollama），每次都超时；
- 限流/节流类插件把消息吃掉了；
- 一个插件装了 13 个 LLM 工具，把上下文挤爆。

**处置**：把插件目录整体挪走做隔离（`plugins_quarantine_<date>/`），只保留三件套（记忆、安全、自己的小插件），重启验证。**装插件前先看它开不开外网连接、注册几个工具**。

---

## 5. 配置文件带 BOM，改完不生效

AstrBot 的 `cmd_config.json` 是 `utf-8-sig`。用某些编辑器写回后会带 BOM 或换编码，程序读失败/静默回退。

另外 **AstrBot 会把未知的顶层键删掉**（启动日志 `Config key removed: xxx`）。比如 `computer_use_runtime` 必须写在 `provider_settings` 下，写顶层会被删。

正确改配置的姿势：

```bash
docker stop astrbot
python3 - <<'PY'
import json
p='/opt/qqbot/astrbot/data/cmd_config.json'
d=json.load(open(p,encoding='utf-8-sig'))
d.setdefault('provider_settings',{})['computer_use_runtime']='local'
json.dump(d,open(p,'w',encoding='utf-8-sig'),ensure_ascii=False,indent=2)
PY
docker start astrbot
```

---

## 6. 网页打不开，但服务是好的

**症状**：浏览器 `ERR_CONNECTION_REFUSED`，`curl 127.0.0.1:6185` 也是 000。

**根因**：本机到服务器的 SSH 隧道断了（常见于电脑休眠/重启后 PM2 没拉起）。

**解法**：把隧道交给 PM2 管理，并写入开机自启：

```bash
pm2 start "ssh -N -L 6185:127.0.0.1:6185 -L 5099:127.0.0.1:5099 -L 6081:127.0.0.1:6081 root@YOUR_SERVER" --name qqbot-tunnel
pm2 save
```

**坑**：Windows 上用 `.cmd` 启动脚本时，如果脚本文件是 UTF-8 且路径含中文，`cmd.exe` 会按 GBK 解析成乱码导致找不到 pm2。**启动脚本要纯 ASCII，用 `%~dp0` 定位**。

---

## 7. PowerShell 里 ssh 传命令，引号全被吃掉

**症状**：`ssh root@host "python3 -c \"print(1)\""` 各种 `unexpected EOF` / `syntax error near (`。

**解法**：**不要在命令行里内联复杂脚本**。把脚本写成 `.sh` / `.py` 文件，`scp` 上去，`sed -i 's/\r$//'` 去 CRLF 后 `bash` 执行。

同理，`docker exec container python3 - <<'PY'` 要加 `-i`，否则 heredoc 的 stdin 不会传进去（表现为命令静默无输出）。

---

## 8. 容器里跑的 QQ 没有 GPU，别开硬件加速

SnowLuma 的 Linux QQ 在无 GPU 环境必须加：

```
SNOWLUMA_QQ_FLAGS="--disable-gpu --disable-software-rasterizer --disable-gpu-compositing"
```

否则客户端启动即崩。另外需要 `shm_size: 1gb`、`cap_add: SYS_PTRACE`、`security_opt: seccomp=unconfined`。

---

## 9. 扫码二维码只有 2 分钟

SnowLuma 登录二维码有效期比文档写的短得多。做成「用户说好了 → 立刻截图生成 → 弹到屏幕」的流程，别提前十分钟发。

容器里没有 `xdotool` 时，可以 `docker restart snowluma` 直接换一张新码；有 `xdotool` 时可以点「刷新」：

```bash
docker exec snowluma sh -c 'DISPLAY=:1 xdotool mousemove 837 400 click 1'
docker exec snowluma sh -c 'ffmpeg -y -loglevel error -f x11grab -video_size 1280x720 -i :1 -frames:v 1 /tmp/shot.png'
```

---

## 10. 别让「自动」功能刷屏

空间自动评论、主动问候这类功能，一定要有：**去重键**（如 `hostuin:fid`）、**每日上限**、**冷却时间**。否则早期版本会给同一条动态连评 5 条。

---

## 11. 改密码/改配置后一定要验证旧值失效

改了 `users.json` 的密码，要实测：旧密码登录失败、新密码成功、会话不受影响。改 `admins_id` 同理——**配置写了不等于生效**，要去看日志和实际行为。

---

## 12. 定时任务不要挤在同一分钟

`*/5` 的自检、`*/2` 的桥接、`03:00` 的摘要、`04:00` 的备份如果全挤在一起，2G 机器会被瞬时打满。错开分钟，并给备份加 `nice -n 19`。
