# qq-ai-companion · 一个能自己照顾自己的 QQ 机器人

[![ci](https://github.com/LYZ0125/whale-qqbot/actions/workflows/ci.yml/badge.svg)](https://github.com/LYZ0125/whale-qqbot/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/LYZ0125/whale-qqbot)](https://github.com/LYZ0125/whale-qqbot/releases)
![license](https://img.shields.io/github/license/LYZ0125/whale-qqbot)

> 用 Docker Compose 在一个 2 核 2G 的云服务器上，跑一个微信化/QQ 化的 AI 陪伴机器人。
> 连续运行 30+ 天，带记忆、省钱、自检、掉线自愈、白名单权限与运维通道。

这个仓库不是「又一个 AstrBot 教程」，它记录的是**一台便宜服务器上长期跑一个 LLM 机器人会遇到的所有真实问题**，以及我是怎么把它们一个个解决的：内存换页把整机卡死、QQ 掉登录后假死、插件互相打架、上下文烧 token、配置文件 BOM 坑……

---

## 它能做什么

| 能力 | 实现 |
|---|---|
| QQ 收发消息 | [AstrBot](https://github.com/AstrBotDevs/AstrBot) + [SnowLuma](https://github.com/Motricseven7/SnowLuma)（容器里跑 Linux QQ） |
| 长期记忆 | LivingMemory 插件 + 智谱 `embedding-3` 向量 |
| 省 token | 每日 03:00 把当天对话压成摘要再重置会话；上下文窗口收紧 |
| 拟人化 | 分段回复、拒绝 AI 腔、主动分享、情绪与「哄不好」机制 |
| 安全 | 敏感词库（可自动拒好友/删消息）、管理员白名单、工具权限按角色分级 |
| 自检与告警 | 每 10 分钟自检（预热期不误报）、掉线看门狗、磁盘/内存/负载阈值 |
| 运维 | 聊天里发一行命令 → 宿主机 agent 执行（白名单）；每日备份；日志轮转 |
| 附加 | QQ 空间自动点赞/评论、每日动态、周报 |

## 架构

```
        ┌───────────── 你的手机 QQ ─────────────┐
        │                                      │
        ▼                                      ▼
 ┌──────────────┐   反向 WebSocket    ┌───────────────┐
 │  SnowLuma    │ ─────────────────▶ │   AstrBot     │
 │ (Linux QQ)   │  127.0.0.1:6199    │  (LLM / 插件)  │
 └──────────────┘                    └───────┬───────┘
        │ 127.0.0.1:5099 WebUI               │
        │ 127.0.0.1:6081 noVNC 扫码           │ 127.0.0.1:6185 WebUI
        │                                    │
        └────────── 全部只绑回环 ─────────────┘
                         ▲
                         │ SSH 隧道（本地 5099/6081/6185）
                   你的电脑
```

宿主机上还有一组定时任务：每日摘要重置、掉线看门狗、预算检查、周报、风险巡检、备份、自检。
以及一个「纸条」通道：机器人在聊天里收到的运维指令写成文件，宿主机 agent 轮询执行后回写结果。

## 它跑起来的样子

配套的「小院 · 看板」（[xiaoyuan-site](https://github.com/LYZ0125/xiaoyuan-site)）把每天的日记汇成了一份只有家里人能看的数据看板：

![小院看板](docs/assets/dashboard-top.jpg)

> 截图是脱敏的演示数据（看的是「日常」，默认不显示运维记录）。

## 快速开始

```bash
# 1) 准备
git clone https://github.com/LYZ0125/whale-qqbot.git && cd whale-qqbot
cp deploy/.env.example deploy/.env && vi deploy/.env      # 填 token / 密码
mkdir -p data/astrbot data/snowluma

# 2) 起服务（两个容器都只绑 127.0.0.1）
cd deploy && docker compose -f docker-compose.example.yml up -d

# 3) 扫码登录 QQ
#    本地开隧道后打开 noVNC：http://127.0.0.1:6081/vnc.html
#    扫完记得勾「自动登录」，否则重启后不会自恢复（见踩坑 #2）

# 4) AstrBot：http://127.0.0.1:6185 配模型与人格
#    OneBot v11 反向 WS 端口 6199，token 填 .env 里的 ONEBOT_WS_TOKEN

# 5) 装定时任务
sudo cp scripts/*.py scripts/*.sh /opt/qqbot/
sudo crontab -e    # 参考 docs/cron.example
```

## 目录

```
deploy/
  docker-compose.example.yml   两个容器的编排（只绑回环）
  .env.example                 所有需要你填的东西
  scripts/                     每日摘要 / 看门狗 / 预算 / 周报 / 备份 / 自检
  scripts/ops/                 宿主机运维 agent（白名单执行）
  plugins/                     自己写的小插件（adminpin 等）
docs/
  architecture.md              数据流与状态文件
  pitfalls.md                  ★ 踩坑手册（12 条，都是真踩过的）
  deploy.md                    从零到跑通的部署指南
  article-30-days.md           长文版（给普通读者）
  cron.example                 定时任务样例
.github/
  workflows/ci.yml             CI：py_compile / bash -n / 密钥泄漏扫描
  ISSUE_TEMPLATE/              issue 模板
CONTRIBUTING.md               参与贡献
```

## 实测成本

- 服务器：2 核 2G 轻量云，约 100 元/年（活动价）
- 模型：DeepSeek `deepseek-flash`，一天几十次对话 ≈ **0.06 元/天**（开启缓存后更低）
- 向量：智谱 `embedding-3`，几乎可忽略
- 合计：**约 1 元/周**

## 已知限制

- SnowLuma 跑的是 Linux 版 QQ，**掉登录后必须人工扫码**；扫码时勾「自动登录」能让多数重启自恢复
- 服务器 1.6~2G 内存是硬约束，别在同一台机器上跑重型插件
- 用的是第三方 QQ 客户端，**存在账号风控风险**，别拿主号折腾

## 踩坑手册

真正的干货在 [docs/pitfalls.md](docs/pitfalls.md)：内存换页导致的整机假死、QQ 掉线 8 天的复盘、插件冲突、上下文省钱的正确姿势、配置 BOM 坑、PowerShell/ssh 引号坑……

面向普通读者的长文版：[docs/article-30-days.md](docs/article-30-days.md)（「我让一个 QQ 陪伴机器人稳定跑了 30 天，踩了 12 个坑」）。

## License

MIT
