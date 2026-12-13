#!/usr/bin/env bash
# 每日 03:00 由 cron 调用：停容器 → 生成摘要并重置 → 立即重启（全天运行）
LOG=/opt/qqbot/daily-summary.log
{
  echo "===== $(date '+%F %T') 开始 ====="
  docker stop astrbot >/dev/null 2>&1 || echo "停止 astrbot 失败(可能已停)"
  python3 /opt/qqbot/daily-summary.py || echo "摘要脚本执行失败"

  # 全天运行：摘要后立即重启
  docker start astrbot >/dev/null 2>&1 || echo "重启 astrbot 失败"
  echo "已重启 astrbot"
  echo "===== $(date '+%F %T') 结束 ====="
} >> "$LOG" 2>&1
