#!/bin/bash
# A 服：把新服务器（B）的状态定期同步到容器内共享目录，供鲸鲸查看；并执行鲸鲸下的运维命令
OPS=/opt/qqbot/astrbot/data/ops
KEY=/opt/qqbot/keys/bot2_ops
BHOST=root@YOUR_SERVER_B_IP
LOG=/opt/qqbot/ops.log
mkdir -p "$OPS"

ssh_b() {
  ssh -i "$KEY" -o ConnectTimeout=8 -o ConnectionAttempts=1 \
      -o StrictHostKeyChecking=no -o BatchMode=yes "$BHOST" "$1" 2>&1
}

# ---------- 1. 采集状态 ----------
ST=$(
ssh_b '
echo "时间: $(date "+%F %T")"
echo "负载: $(uptime | sed "s/.*load average: //")"
echo "内存: $(free -m | awk "NR==2{print \$3\"/\"\$2\" MB 已用，可用 \"\$7\" MB\"}")"
echo "磁盘: $(df -h / | awk "NR==2{print \$3\"/\"\$2\" (\"\$5\")\"}")"
echo "容器:"
docker ps --format "  {{.Names}} {{.Status}}" 2>/dev/null
echo "内存占用:"
docker stats --no-stream --format "  {{.Name}} {{.MemUsage}}" 2>/dev/null
echo "最近维护日志:"
tail -3 /opt/bot2/maintenance.log 2>/dev/null | sed "s/^/  /"
' )

if [ -z "$ST" ] || echo "$ST" | grep -qi "timed out\|Connection refused\|No route"; then
  printf '%s\n新服务器（YOUR_SERVER_B_IP）连不上：\n%s\n' "$(date '+%F %T')" "$ST" > "$OPS/status.txt"
  echo "$(date '+%F %T') 连接失败" >> "$LOG"
else
  printf '%s\n' "$ST" > "$OPS/status.txt"
fi

# ---------- 2. 执行鲸鲸下的命令 ----------
if [ -s "$OPS/cmd.txt" ]; then
  CMD=$(head -c 200 "$OPS/cmd.txt" | tr -d '\r\n')
  rm -f "$OPS/cmd.txt"
  case "$CMD" in
    status)  R=$(ssh_b 'uptime; free -m | head -2; docker ps --format "{{.Names}} {{.Status}}"') ;;
    restart) R=$(ssh_b 'cd /opt/bot2 && docker compose restart 2>&1 | tail -4; sleep 5; docker ps --format "{{.Names}} {{.Status}}"') ;;
    start)   R=$(ssh_b 'cd /opt/bot2 && docker compose up -d 2>&1 | tail -4; sleep 5; docker ps --format "{{.Names}} {{.Status}}"') ;;
    stop)    R=$(ssh_b 'cd /opt/bot2 && docker compose stop 2>&1 | tail -3') ;;
    logs)    R=$(ssh_b 'docker logs --tail 40 bot2-astrbot 2>&1 | tail -40') ;;
    reboot)  R=$(ssh_b 'reboot' 2>&1); R="$R（已发送重启指令）" ;;
    *)       R="不支持：$CMD。可用命令：status / restart / start / stop / logs / reboot" ;;
  esac
  printf '%s\n%s\n' "$(date '+%F %T')" "$R" > "$OPS/cmd_result.txt"
  echo "$(date '+%F %T') cmd=$CMD" >> "$LOG"
fi
