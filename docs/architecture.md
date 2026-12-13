# 架构与数据流

## 进程

| 进程 | 位置 | 作用 |
|---|---|---|
| `snowluma` 容器 | 宿主机 Docker | 跑 Linux QQ，提供 OneBot v11 的 HTTP(3000) / 反向 WS 客户端 |
| `astrbot` 容器 | 宿主机 Docker | LLM 编排、插件、人格、会话存储（`data_v4.db`） |
| 宿主机脚本 | `/opt/qqbot/*.py` | 摘要重置、看门狗、自检、预算、周报、备份、运维 agent |
| 本地 SSH 隧道 | 你的电脑（PM2） | 把 5099/6081/6185 端口映射到本地回环 |

## 端口一览（全部只绑 127.0.0.1）

| 端口 | 服务 |
|---|---|
| 6185 | AstrBot WebUI |
| 6199 | OneBot v11 反向 WebSocket（给 snowluma 连） |
| 5099 | SnowLuma WebUI |
| 6081 | noVNC（扫码用） |
| 3000 | OneBot HTTP（宿主机脚本发消息用） |

## 消息流

```
手机QQ ──▶ SnowLuma(Linux QQ) ──WS──▶ AstrBot 适配器
                                      │
                                      ├─ 敏感词/权限检查
                                      ├─ 人格注入 + 记忆检索（LivingMemory）
                                      ├─ LLM 调用（DeepSeek）
                                      └─ 回包 ──HTTP(3000)──▶ 你自己的脚本/定时任务
```

## 状态文件

| 文件 | 作用 |
|---|---|
| `astrbot/data/data_v4.db` | 会话（`conversations`）、人格（`personas`）、用量（`provider_stats`） |
| `astrbot/data/plugin_data/astrbot_plugin_livingmemory/livingmemory.db` | 长期记忆（文档 / 原子 / 图谱） |
| `astrbot/data/ops/cmd.txt` | 「纸条」：机器人写的运维指令 |
| `astrbot/data/ops/cmd_result.txt` | 宿主机 agent 执行后的回执 |
| `/opt/qqbot/qq-watchdog.state` | 看门狗状态（连续失败次数、冷却截止） |
| `/opt/qqbot/budget.state` | 本周花费与上次提醒时间 |

## 权限模型

- `admins_id`：AstrBot 层面的管理员（能碰工具/配置）
- 插件内的 `OWNER_UID`：更细的「谁能发运维指令」
- SnowLuma 只绑回环：外网无法直接连任何端口，必须走隧道

## 为什么要「纸条通道」

机器人只有 LLM 和一组工具，宿主机上的 docker/systemctl 不能直接给容器碰。做法是：

1. 机器人在聊天里收到 owner 的指令（如 `重启`），把一行命令写进 `cmd.txt`；
2. 宿主机 `ops_agent.py`（systemd 常驻）轮询这个文件，按白名单执行；
3. 结果写 `cmd_result.txt`，机器人下一轮读出来回给你。

好处：容器不用挂 `docker.sock`（避免把整台机器交给容器），也能做完整的命令白名单。
