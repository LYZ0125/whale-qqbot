# 我让一个 QQ 陪伴机器人稳定跑了 30 天，踩了 12 个坑

> 一台 2 核 2G 的阿里云轻量、两个 Docker 容器、一张每月 2 块钱的 API 账单。
> 一个月里它没宕过机，但差点被几个「配置问题」坑死——这份记录写给想自己搭的人。

---

## 0. 起因

我想做一个「会聊天的 QQ 机器人」：有记忆、有性格、能主动找你说话，不是那种只会背百科的机器人。

选了 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 做大脑（LLM + 插件 + 人格），
用 [SnowLuma](https://github.com/Motricseven7/SnowLuma) 把 Linux 版 QQ 塞进容器当「手和嘴」；
模型用 DeepSeek 的 `deepseek-flash`（便宜），
向量记忆用智谱 `embedding-3`（几乎不花钱）。

服务器是活动价约 100 元/年的一台轻量：2 核、2G 内存、40G 磁盘、Ubuntu 22.04。
所有端口只绑 `127.0.0.1`，要访问就 SSH 打隧道过来——不把后台直接挂公网。

## 1. 它现在长什么样

```
 ┌──────────────┐  反向 WebSocket   ┌────────────────┐
 │  SnowLuma    │ ───────────────▶ │   AstrBot      │
 │ (Linux QQ)   │  127.0.0.1:6199  │ LLM / 插件 / 人格│
 └──────────────┘                   └───────┬────────┘
    127.0.0.1:5099  WebUI                    │ 127.0.0.1:6185 WebUI
    127.0.0.1:6081  noVNC 扫码               │
        └──────────── SSH 隧道 ─────────────┘
                     你的电脑（PM2 保活，开机自启）
```

宿主机上挂了一组定时任务：

| 时间 | 干什么 |
|---|---|
| 03:00 | 停容器 → 把当天对话压成 200 字摘要 → 重置会话 → 启动 |
| 02:50 | 把当天原文归档进 `archive.db`（早于重置） |
| 每 10 分钟 | 自检：负载 / 内存 / 磁盘 / 容器 / 适配器（开机 10 分钟预热不告警） |
| 每 5 分钟 | QQ 掉线看门狗：掉线就重启 SnowLuma 抢救，三次不行判「需扫码」 |
| 04:00 | 备份（打包数据、脚本、compose 文件，留最近几份） |
| 周六 17:30 | 周报（花费 + 用量） |
| 每天 23:00 | 预算检查（超了就往聊天里「要饭」） |

还有一条「纸条通道」：在聊天里发一句管理指令，AstrBot 把它写成宿主机上的一个小文件，
宿主机 agent 每秒轮询、按白名单执行、把结果写回文件，再让机器人念给你听。
这样「让它自己重启自己」就不需要给它一把真正的 root shell。

## 2. 一个月花了多少钱

| 项目 | 钱 |
|---|---|
| 服务器 | 约 100 元/年（折合约 8 元/月） |
| LLM | 平均 **0.06 元/天**，约 1 元/周 |
| 向量 | 忽略不计 |
| 合计 | **约 1 元/周** |

省钱的关键不是换更便宜的模型，而是「**把上下文压小**」：
每天 03:00 把一天的对话压成 ≤200 字摘要，然后清空会话；
把上下文窗口从 32000 收到 8000，最近消息保留比例降到 3%。

---

## 3. 十二个坑

### ① 登录 QQ 之后整机卡死：swappiness = 0

**症状**：扫码登录后几分钟，SSH 连上去打完字没响应；`ping` 通，22 端口能连，
但拿不到 banner；`docker` 所有命令超时。重启能好，过会儿又卡。

**根因**：`vm.swappiness = 0`。1.6G 内存的小机器，内核**拒绝用 4G 的 swap**，
一有内存压力就走 direct reclaim，一堆进程掉到 `D` 状态，整机假死。
更坑的是 `sysctl` 有三处配置互相覆盖，改了一个地方没用。

**解法**：写一个最后加载的文件：

```ini
# /etc/sysctl.d/99-zz-swap.conf
vm.swappiness = 60
vm.vfs_cache_pressure = 150
vm.min_free_kbytes = 32768
```

改完：`sysctl vm.swappiness` 是 60，`free -m` 能看到 swap 真被用上，
登录后的 load 从 15~29 掉到 0.55。

### ② QQ 掉线后「假死」了 8 天

**症状**：容器全在、进程全活、WebUI 正常，但发消息不回、主动消息发不出去。

**根因**：QQ 登录态被腾讯判失效（客户端弹「身份验证失败，请你重新登录 (s20)」）。
看门狗按设计自动重启了 SnowLuma 三次，救不回来，判定「需人工扫码」后进 6 小时冷却——
然后没人看后台，就这么躺了 8 天。

**解法**：
- 扫码时**一定勾「自动登录」**，多数重启能自恢复；
- 看门狗只管「重启抢救」，别指望它变出二维码；
- 真正的兜底是**外部告警**：掉线超过 N 分钟，往一个不依赖 QQ 的通道推一条。

排查命令：

```bash
curl 'http://127.0.0.1:3000/get_login_info?access_token=xxx'  # 空 = 掉线
grep '适配器已连接' /opt/qqbot/astrbot/data/logs/astrbot.log | tail -3
```

### ③ 「每天摘要」一直在写「0 条对话」

**症状**：任务日志天天成功，会话却越聊越长（有一次涨到 56 万字符）。

**根因**：AstrBot 某版本把消息 `content` 从 `[{type:"text"}]` 列表改成了**纯字符串**，
摘要脚本只认列表，永远匹配不到；而且重置时容器还在跑，内存里的旧会话会覆盖数据库。

**正确顺序**：

```
03:00  docker stop astrbot
       读 data_v4.db 的 conversations → 压成摘要 → 写回一条 system_reminder
       docker start astrbot
```

摘要要用两种 `content` 格式都能解，还要过滤掉 `[CronJob]`、`Output your last task result below.` 这类噪音。

### ④ 装插件把机器人搞挂

一口气装了二十来个插件之后，机器人不回话了，日志刷 `ConnectError`。
查明有三类罪魁：一个 TTS 插件默认连 `http://127.0.0.1:11434`（Ollama）每次都超时；
一个限流插件把消息吃掉了；一个插件注册了 13 个 LLM 工具把上下文挤爆。

**处置**：把插件目录整体移走隔离（`plugins_quarantine_<date>/`），只留三件套（记忆、安全、自己的小插件），重启验证。
**装插件前先看它连不连外网、注册几个工具。**

### ⑤ 配置文件带 BOM；未知键会被删

`cmd_config.json` 是 `utf-8-sig`；用某些编辑器写回去会带 BOM 或换编码，程序读失败还静默。

更阴的是 **AstrBot 会删掉未知的顶层键**，启动日志只写一句
`Config key removed: computer_use_runtime`。
比如开关「命令行工具」的 `computer_use_runtime` 必须写在 `provider_settings` 下，写到顶层直接被删。

```bash
docker stop astrbot    # 一定要先停！直接在跑着的时候改，内存里的旧配置会写回来
python3 - <<'PY'
import json
p='/opt/qqbot/astrbot/data/cmd_config.json'
d=json.load(open(p,encoding='utf-8-sig'))
d.setdefault('provider_settings',{})['computer_use_runtime']='local'
json.dump(d,open(p,'w',encoding='utf-8-sig'),ensure_ascii=False,indent=2)
PY
docker start astrbot
```

### ⑥ 网页打不开，但服务是好的

本地的 SSH 隧道断了（电脑休眠/重启后 PM2 没拉起）。用 PM2 管隧道并设开机自启；
Windows 上启动脚本别用中文路径、别存成 UTF-8，`cmd.exe` 按 GBK 解析会变乱码，
脚本要纯 ASCII，用 `%~dp0` 找路径。

### ⑦ PowerShell 里 ssh 传命令，引号全被吃掉

`ssh root@host "python3 -c \"print(1)\""` 会各种 `unexpected EOF`。
**不要内联复杂脚本**：本地写成 `.sh` / `.py`，`scp` 上去，`sed -i 's/\r$//'` 去 CRLF，再 `bash`。
同理 `docker exec container python3 - <<'PY'` 要加 `-i`，否则 heredoc 的 stdin 进不去，表现为「没输出」。

### ⑧ 容器里的 QQ 没有 GPU

必须加：

```
SNOWLUMA_QQ_FLAGS="--disable-gpu --disable-software-rasterizer --disable-gpu-compositing"
```

还要 `shm_size: 1gb`、`cap_add: [SYS_PTRACE]`、`security_opt: seccomp=unconfined`。

### ⑨ 登录二维码只有 2 分钟

比文档写的短得多。流程改成：用户说「好了」→ 立刻截图 → 弹到屏幕 → 后台轮询。
容器里没有 xdotool 就 `docker restart snowluma` 换新码；有的话点「刷新」：

```bash
docker exec snowluma sh -c 'DISPLAY=:1 xdotool mousemove 837 400 click 1'
docker exec snowluma sh -c 'ffmpeg -y -loglevel error -f x11grab -video_size 1280x720 -i :1 -frames:v 1 /tmp/shot.png'
```

### ⑩ 别让「自动」功能刷屏

空间自动评论、主动问候，一定要有去重键（`hostuin:fid`）、每日上限、冷却时间。
早期版本给同一条动态连评 5 条——社死现场。

### ⑪ 改了就要验证「旧值失效」

改完密码要测：旧密码登录失败、新密码成功、会话不受影响；
改完 `admins_id` 要看日志和实际行为。**写了配置 ≠ 生效。**

### ⑫ 定时任务别挤同一分钟

`*/5` 的自检、`*/2` 的桥接、03:00 的摘要、04:00 的备份挤在一起，2G 机器会被瞬间打满。
错开分钟，备份加 `nice -n 19`。

---

## 4. 学到的三件事

1. **先修「会不会死」，再修「好不好用」。** swappiness、内存、OOM 这类是地基；
   人格、语气这些是地板以上的事。
2. **任何自动恢复都要有「人工能接手」的口子。** 看门狗会重启，但不会扫码；
   所以掉线一定要有一个不依赖 QQ 的告警出口。
3. **验证要闭环。** 每一步都看日志、发一条真实消息、检查旧值是否真的失效。
   一次「以为改好了」的静默失败，代价可能是 8 天。

---

## 5. 开源

仓库：[`whale-qqbot`](https://github.com/你的账号/whale-qqbot)（刚整理好，欢迎 PR）

里面是：docker compose 样例、`.env.example`、12 个运维脚本、一个 adminPIN 小插件、
`docs/pitfalls.md`（上面 12 条的详细版）和 `docs/architecture.md`。

> 用第三方 QQ 客户端有账号风控风险，别拿主号折腾。
