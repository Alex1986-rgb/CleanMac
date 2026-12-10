# Автопилот как часы: надёжность 1–8

Дата: 10.12.2026 · Проект: CleanMac · Цель версии 2.64.0

1. Heartbeat: каждый прогон пишет `~/mac-optimizer/heartbeat`.
2. Watchdog: отдельный LaunchAgent раз в 10 минут; heartbeat старше 10 минут →
   `launchctl kickstart -k`, запись в `watchdog.log`.
3. Ротация `optimize.log` и `metrics.jsonl` при 1 МБ, атомарная запись `state.json`.
4. Тяжёлая чистка только в простое ≥60 с или на питании; на критическом диске — сразу.
5. Ladder диска: 20 ГБ — инфо раз в сутки; 10 ГБ — чистка кешей (6 ч); 5 ГБ — кеши +
   thin снапшотов (1 ч) + уведомление с топ-папками.
6. `ctl.sh doctor` — статус агента, heartbeat, диск, swap, последние ошибки.
7. launchd-гигиена: ProcessType Background, Nice, LowPriorityIO, ThrottleInterval;
   удалить мёртвый `com.krylan.autoupdate` (git pull чужого кода).
8. История метрик раз в час + тесты на новый контур.

Проверка: `bash -n`, тесты, живой прогон с фейковыми порогами, пересборка .app.
