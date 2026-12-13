#!/bin/bash
# A 服（鲸鲸）管理员通道：爹的 QQ 管理指令 → 宿主机执行
Q=/opt/qqbot/astrbot/data/admin/queue
TOKEN=REPLACE_WITH_YOUR_ONEBOT_TOKEN
OWNER=YOUR_OWNER_QQ
API="http://127.0.0.1:3000"
LOG=/opt/qqbot/owner-agent.log
mkdir -p "$Q"

send() {
  curl -s --max-time 10 "$API/send_private_msg" \
    --data-urlencode "access_token=$TOKEN" \
    --data-urlencode "user_id=$OWNER" \
    --data-urlencode "message=$1" >/dev/null 2>&1
}

for f in "$Q"/*.json; do
  [ -e "$f" ] || continue
  cmd=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1],encoding='utf-8'))['cmd'])" "$f" 2>/dev/null)
  [ -z "$cmd" ] && { rm -f "$f"; continue; }
  key=$(echo "$cmd" | awk '{print $1}')
  arg=$(echo "$cmd" | cut -d' ' -f2-)

  case "$key" in
    帮助|help)
      out="管理指令：
状态 / 磁盘 / 内存 / 日志 N / 重启 / 插件 / 配置 / 用户 / 发消息 QQ号 内容
（只认这几个词开头，别的话照样跟鲸鲸聊）" ;;
    状态|status)
      out=$(echo "=== 系统 ==="; uptime; echo; free -m | head -2; echo; df -h / | tail -1; echo "=== 容器 ==="; docker ps --format '{{.Names}} {{.Status}}') ;;
    磁盘|disk)
      out=$(df -h / ; du -sh /opt/qqbot 2>/dev/null) ;;
    内存|mem)
      out=$(free -m; echo; docker stats --no-stream --format '{{.Name}} {{.MemUsage}}') ;;
    日志|log)
      n=30; [ -n "$arg" ] && n=$arg
      out=$(docker logs --tail "$n" astrbot 2>&1 | tail -40) ;;
    重启|restart)
      docker restart astrbot snowluma >/dev/null 2>&1
      sleep 12
      out=$(echo "已重启"; docker ps --format '{{.Names}} {{.Status}}') ;;
    插件|plugins)
      out=$(ls -1 /opt/qqbot/astrbot/data/plugins/) ;;
    配置|conf)
      out=$(python3 -c "
import json
d=json.load(open('/opt/qqbot/astrbot/data/cmd_config.json',encoding='utf-8-sig'))
m=d['agent_runner']['config']['model']
print('模型',m.get('provider_id'),'ctx',m.get('max_context_tokens'))
print('联网',d['provider_settings'].get('web_search'))
print('工具',repr(d['provider_settings'].get('computer_use_runtime')))
print('管理员',d.get('admins_id'))
") ;;
    用户|users)
      out=$(python3 -c "
import sqlite3
c=sqlite3.connect('/opt/qqbot/astrbot/data/data_v4.db')
print('会话数',c.execute('select count(*) from conversations').fetchone()[0])
for r in c.execute('select conversation_id,updated_at from conversations order by updated_at desc limit 5'):
    print(r[0], r[1])
") ;;
    发消息|send)
      t_uid=$(echo "$arg" | awk '{print $1}')
      t_msg=$(echo "$arg" | cut -d' ' -f2-)
      curl -s --max-time 10 "$API/send_private_msg" \
        --data-urlencode "access_token=$TOKEN" \
        --data-urlencode "user_id=$t_uid" \
        --data-urlencode "message=$t_msg" >/dev/null 2>&1
      out="已发送给 $t_uid" ;;
    *)
      out="不认识的指令：$key（发「帮助」看列表）" ;;
  esac

  out=$(printf '%s' "$out" | head -c 1800)
  send "$out"
  { echo "[$(date '+%F %T')] $cmd"; echo "$out" | head -5; echo "---"; } >> "$LOG"
  rm -f "$f"
done
