# 从零到跑通：一份能照着敲的部署指南

> 假设你有一台干净的 Ubuntu 22.04 云服务器（1 核 1G 起步，建议 2 核 2G），
> 一个专门用来当机器人的 QQ 小号（**别用主号**），
> 和一台能开浏览器、能 `ssh` 的电脑。
>
> 全程约 40 分钟；最容易翻车的三处：**扫码二维码只有 2 分钟**、**内存配置**、**改配置要重启**。

---

## 0. 先对一下清单

| 东西 | 说明 |
|---|---|
| 服务器 | Ubuntu 22.04，2C2G，40G 盘，公网 IP |
| QQ | 小号一个（能扫码登录手机 QQ） |
| LLM Key | 例：DeepSeek（`deepseek-flash`，很便宜） |
| 向量 Key | 例：智谱 `embedding-3`（可选，要长期记忆才需要） |
| 本地 | 能开终端的电脑（Windows 也行） |

## 1. 系统准备

```bash
# 时区
timedatectl set-timezone Asia/Shanghai

# 4G swap（小内存机器必须有；注意 swappiness 一定要开，见 pitfalls #1）
fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
cat > /etc/sysctl.d/99-zz-swap.conf <<'EOF'
vm.swappiness = 60
vm.vfs_cache_pressure = 150
vm.min_free_kbytes = 32768
EOF
sysctl --system

# Docker（Ubuntu 官方源）
apt-get update && apt-get install -y ca-certificates curl gnupg
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin

# Docker 日志别无限涨
cat > /etc/docker/daemon.json <<'EOF'
{"log-driver":"json-file","log-opts":{"max-size":"20m","max-file":"3"},"live-restore":true}
EOF
systemctl enable --now docker
```

## 2. 目录与编排

```bash
mkdir -p /opt/qqbot /opt/qqbot/astrbot/data /opt/qqbot/snowluma/data
cd /opt/qqbot
cp <repo>/deploy/docker-compose.example.yml docker-compose.yml
cp <repo>/deploy/.env.example .env && nano .env      # 所有 token/密码在这里
docker compose up -d
docker compose ps
```

要点（都已在示例 compose 里）：

- 两个容器：`astrbot`（`soulter/astrbot:latest`）与 `snowluma`（Linux QQ）；
- **所有端口只绑 `127.0.0.1`**：6185 / 6199 / 5099 / 6081 / 3000；
- SnowLuma 需要 `shm_size: 1gb`、`cap_add: [SYS_PTRACE]`、`security_opt: [seccomp=unconfined]`；
- Linux QQ 没有 GPU：用 `SNOWLUMA_QQ_FLAGS="--disable-gpu --disable-software-rasterizer --disable-gpu-compositing"`；
- 两个服务都设 `restart: unless-stopped`。

## 3. 扫码登录 QQ（最容易翻车的一步）

本机先开隧道（后面第 8 步会讲 PM2 保活）：

```bash
ssh -N -L 5099:127.0.0.1:5099 -L 6081:127.0.0.1:6081 -L 6185:127.0.0.1:6185 root@YOUR_SERVER
```

浏览器开 `http://127.0.0.1:6081/vnc.html`（密码在 .env），看到 QQ 登录窗口：

1. 手机 QQ 扫屏幕上的二维码（**有效期只有约 2 分钟**，过期就 `docker restart snowluma` 换码）；
2. 手机上点「确认登录」；
3. 桌面 QQ 窗口里**勾上「自动登录」**（不勾的话，重启后不会自恢复）。

验证：

```bash
curl 'http://127.0.0.1:3000/get_login_info?access_token=YOUR_HTTP_TOKEN'
# {"status":"ok","retcode":0,"data":{"user_id":...,"nickname":"..."}}
```

## 4. AstrBot 第一次配置（WebUI 6185）

打开 `http://127.0.0.1:6185`，用初始账号 `astrbot` / 初始密码登录（在容器日志里能看到），先改密码。

**4.1 模型**：模型提供商 → 新建 → OpenAI 兼容 → 填 `api_base`、`api_key`、模型名（例 `deepseek-flash`）。

**4.2 接入 OneBot（让 AstrBot 收到 QQ 消息）**：
消息平台 → 新增 → `aiocqhttp`（OneBot v11）：
- 反向 WebSocket 监听 `0.0.0.0:6199`，token = `.env` 的 `ONEBOT_WS_TOKEN`；
- 到 SnowLuma WebUI（5099）→ 网络 → 反向 WS 客户端：`ws://astrbot:6199/ws`，同 token。
- 看到日志 `aiocqhttp(OneBot v11) 适配器已连接` 就通了。

**4.3 人格**：人格设定 → 写你自己的 system prompt（可参考仓库里的思路：短句、口语、不用 Markdown、有自己的情绪）。

**4.4 关键配置**（`data/cmd_config.json` 里）：
- `admins_id`：管理员 QQ 号（**只有他们能用管理/工具**）；
- `provider_settings.computer_use_runtime`：要不要开本地 shell 工具（开就 `local`，不开口留空）；
- `provider_settings.computer_use_require_admin`：`true`；
- 上下文：`max_context_tokens` 8000、`compression.keep_recent_ratio` 0.03。

> **改 `cmd_config.json` 的正确姿势**：`docker stop astrbot` → 改 → `docker start astrbot`。
> 容器在跑的时候改文件，AstrBot 退出时会把内存里的旧配置写回去。

## 5. 长期记忆（可选）

装 LivingMemory 插件，配 embedding provider（例如智谱 `embedding-3`）。
两个坑：
- 向量维度在 provider 里必须**显式写** `embedding_dimensions`（例 2048），否则报「无效的嵌入向量维度: 0」；
- `memory_scope_mode = "user"` 才是按用户隔离；`legacy` 其实按 session 隔离（不是全局）。

## 6. 省 token：每日摘要重置

把 `deploy/scripts/` 的脚本拷到 `/opt/qqbot/`，然后 `crontab -e` 照 `docs/cron.example` 配：

```
0 3 * * *   /opt/qqbot/daily-reset.sh >> /opt/qqbot/maintenance.log 2>&1
*/5 * * * * /usr/bin/python3 /opt/qqbot/qq-watchdog.py >> /opt/qqbot/maintenance.log 2>&1
*/10 * * * * /usr/bin/python3 /opt/qqbot/selfcheck.py >> /opt/qqbot/maintenance.log 2>&1
0 23 * * *  /usr/bin/python3 /opt/qqbot/budget-check.py >> /opt/qqbot/maintenance.log 2>&1
30 17 * * 6 /usr/bin/python3 /opt/qqbot/weekly-report.py >> /opt/qqbot/maintenance.log 2>&1
0 4 * * *   nice -n 19 /opt/qqbot/backup.sh >> /opt/qqbot/maintenance.log 2>&1
```

`daily-reset.sh` 干的事：**停容器 → 读 data_v4.db → 调 LLM 压成 ≤200 字摘要 → 写回 → 启容器**。
脚本里的测试 token / 路径要改成你自己的。

## 7. 验证清单

```bash
# 1) 容器都活着、QQ 在线
docker compose ps
curl -s 'http://127.0.0.1:3000/get_login_info?access_token=...'

# 2) 适配器连上了
grep '适配器已连接' /opt/qqbot/astrbot/data/logs/astrbot.log | tail -1

# 3) 发一条消息试试（自己发，看有没有回）
# 4) 定时任务存在
crontab -l
# 5) 内存没爆、swap 有被用上
free -m; sysctl vm.swappiness
```

## 8. 隧道 + 开机自启（本地电脑）

```bash
# 本地用 PM2 管一条 ssh -N -L 隧道
pm2 start "ssh -N -L 6185:127.0.0.1:6185 -L 5099:127.0.0.1:5099 -L 6081:127.0.0.1:6081 root@YOUR_SERVER" --name qqbot-tunnel
pm2 save
# Windows 用任务计划：登录时执行 pm2 resurrect
```

Windows 注意：启动脚本用 `.cmd`、**纯 ASCII**、用 `%~dp0` 找路径（中文路径会被 cmd 按 GBK 解析成乱码）。

## 9. 出问题了？

先看 [`docs/pitfalls.md`](pitfalls.md) 的 12 条，九成问题都在里面。
常见检查顺序：

```
docker compose ps  →  docker logs --tail 100 astrbot  →  grep '适配器已连接' 日志
→  curl get_login_info  →  free -m / sysctl vm.swappiness  →  crontab -l
```
