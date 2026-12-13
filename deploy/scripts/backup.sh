#!/bin/bash
# 通用每日备份：数据目录 + 脚本 + compose，保留 7 天
# 用法: backup.sh <服务目录> <名称>   例: backup.sh /opt/qqbot qqbot
set -e
DIR="${1:?usage: backup.sh <dir> <name>}"
NAME="${2:?usage: backup.sh <dir> <name>}"
DATE=$(date +%Y-%m-%d)
BK=/opt/backups
mkdir -p "$BK"
cd "$DIR"
if ! tar czf "$BK/${NAME}-${DATE}.tgz" astrbot/data *.py *.sh docker-compose.yml 2>/dev/null; then
  tar czf "$BK/${NAME}-${DATE}.tgz" astrbot/data
fi
find "$BK" -name "${NAME}-*.tgz" -mtime +7 -delete
echo "[$(date '+%F %T')] backup OK: $BK/${NAME}-${DATE}.tgz ($(du -h "$BK/${NAME}-${DATE}.tgz" | cut -f1))"
