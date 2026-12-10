#!/bin/bash
# Управление авто-оптимизатором: ./ctl.sh start|stop|status|log|dashboard
PLIST="$HOME/Library/LaunchAgents/com.macbook.optimizer.plist"
LABEL="com.macbook.optimizer"
DIR="$HOME/mac-optimizer"
UID_=$(id -u)

WD_LABEL="$LABEL.watchdog"
WD_PLIST="$HOME/Library/LaunchAgents/$WD_LABEL.plist"

case "$1" in
  start)
    launchctl bootout "gui/$UID_/$LABEL" 2>/dev/null
    launchctl bootstrap "gui/$UID_" "$PLIST" && echo "✅ Авто-оптимизатор запущен (проверка каждую минуту)"
    launchctl bootout "gui/$UID_/$WD_LABEL" 2>/dev/null
    launchctl bootstrap "gui/$UID_" "$WD_PLIST" 2>/dev/null
    ;;
  stop)
    launchctl bootout "gui/$UID_/$LABEL" 2>/dev/null && echo "⏹  Авто-оптимизатор остановлен"
    launchctl bootout "gui/$UID_/$WD_LABEL" 2>/dev/null
    ;;
  status)
    if launchctl list | grep -q "$LABEL"; then echo "🟢 Работает"; else echo "🔴 Остановлен"; fi
    echo "--- текущие метрики ---"; cat "$DIR/state.json" 2>/dev/null
    ;;
  log)
    tail -20 "$DIR/optimize.log" 2>/dev/null || echo "(лог пуст — пиков не было)";;
  dashboard)
    bash "$DIR/dashboard.sh";;
  doctor)
    echo "=== Автопилот: $LABEL ==="
    if launchctl print "gui/$UID_/$LABEL" >/dev/null 2>&1; then echo "🟢 Загружен"; else echo "🔴 Не загружен"; fi
    if launchctl print "gui/$UID_/$WD_LABEL" >/dev/null 2>&1; then echo "Watchdog: 🟢 загружен"; else echo "Watchdog: 🔴 нет"; fi
    hb="$DIR/heartbeat"
    if [ -f "$hb" ]; then
      last=$(cat "$hb" 2>/dev/null)
      age=$(( $(date +%s) - ${last:-0} ))
      echo "Heartbeat: ${age}с назад"
      [ "$age" -gt 600 ] && echo "⚠️  Протух (>10 мин) — watchdog должен перезапустить"
    else
      echo "Heartbeat: нет (агент ещё не запускался)"
    fi
    echo "--- диск ---"; df -h /System/Volumes/Data 2>/dev/null | tail -1
    echo "--- swap ---"; sysctl -n vm.swapusage
    echo "--- state ---"; cat "$DIR/state.json" 2>/dev/null; echo
    echo "--- оптимизатор ---"; tail -5 "$DIR/optimize.log" 2>/dev/null
    echo "--- watchdog ---"; tail -3 "$DIR/watchdog.log" 2>/dev/null;;
  test)   # принудительно прогнать оптимизатор сейчас (без ожидания простоя)
    DISK_IGNORE_IDLE=1 bash "$DIR/optimize.sh"; echo "Прогон выполнен. Лог:"; tail -5 "$DIR/optimize.log" 2>/dev/null;;
  *)
    echo "Использование: ctl.sh {start|stop|status|log|dashboard|doctor|test}";;
esac
