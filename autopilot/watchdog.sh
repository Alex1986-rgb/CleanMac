#!/bin/bash
# Watchdog автопилота. Отдельный LaunchAgent раз в 10 минут проверяет heartbeat.
# optimize.sh пишет heartbeat в начале каждого прогона. Если он старше 10 минут,
# агент завис (launchd не запускает второй экземпляр) или выгружен — будим его.
DIR="$HOME/mac-optimizer"
HB="$DIR/heartbeat"
LOG="$DIR/watchdog.log"
LABEL="com.macbook.optimizer"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID_=$(id -u)
STALE_SEC=600

now=$(date +%s)
last=0
have_hb=0
[ -f "$HB" ] && { read -r last < "$HB" 2>/dev/null; have_hb=1; }
age=$(( now - ${last:-0} ))
[ "$have_hb" -eq 1 ] && [ "$age" -lt "$STALE_SEC" ] && exit 0

if [ "$have_hb" -eq 1 ]; then why="heartbeat ${age}s > ${STALE_SEC}s"
else why="heartbeat отсутствует"; fi
echo "$(date '+%Y-%m-%d %H:%M:%S')  ${why} — перезапускаю $LABEL" >> "$LOG"
if launchctl print "gui/$UID_/$LABEL" >/dev/null 2>&1; then
  launchctl kickstart -k "gui/$UID_/$LABEL" 2>/dev/null
else
  launchctl bootstrap "gui/$UID_" "$PLIST" 2>/dev/null || launchctl load "$PLIST" 2>/dev/null
fi
# Свой штамп, чтобы за 10 минут не устроить шторм перезапусков.
date +%s > "$HB"

sz=$(wc -c < "$LOG" 2>/dev/null | tr -d ' ')
[ "${sz:-0}" -gt 1048576 ] && mv -f "$LOG" "$LOG.1" 2>/dev/null
exit 0
