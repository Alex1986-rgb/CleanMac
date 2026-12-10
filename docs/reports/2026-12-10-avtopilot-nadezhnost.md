# Автопилот как часы: 1–8 выполнено

Дата: 10.12.2026 · Проект: CleanMac · Версия 2.64.0

## Сделано

1. **Heartbeat.** `optimize.sh` пишет `~/mac-optimizer/heartbeat` в начале каждого прогона
   (atomic temp+mv), даже если дальше нет пика.
2. **Watchdog.** Новый `autopilot/watchdog.sh` + LaunchAgent `com.macbook.optimizer.watchdog`
   (раз в 10 минут, RunAtLoad): heartbeat старше 600 с или отсутствует → `launchctl kickstart -k`
   основного агента, запись в `watchdog.log`, штамп в heartbeat против шторма.
   Проверено вживую: при установке протухший heartbeat → перезапуск, state обновился.
3. **Ротация и атомарность.** `optimize.log` и `metrics.jsonl` — 1 МБ + один архив.
   `state.json` пишется через `$STATE.tmp` + `mv`.
4. **Не мешает работе.** Тяжёлая чистка только при простое ≥60 с (`HIDIdleTime`) или на
   `AC Power`; на критическом диске — сразу. `ctl.sh test` форсирует (`DISK_IGNORE_IDLE=1`).
5. **Ступени диска.** 20 ГБ — напоминание раз в сутки; 10 ГБ — чистка кешей раз в 6 ч;
   5 ГБ — кеши + `tmutil thinlocalsnapshots` раз в час + топ-3 папки в уведомлении.
   Прогресс фиксируется в `.last_disk_action` / `.last_disk_urgent`, сбой — 30 минут.
6. **`ctl.sh doctor`.** Загрузка обоих агентов, возраст heartbeat, диск, swap, state,
   хвосты `optimize.log` и `watchdog.log`.
7. **launchd-гигиена.** `ThrottleInterval 120`; удалён мёртвый `com.krylan.autoupdate`
   (git pull публичного репо и запуск исходника — риск исполнения чужого кода).
8. **История метрик.** `metrics.jsonl` раз в час: диск, swap, свободная память, давление.

## Проверки

- Тесты 259/259 (новые: ступени, простой/питание, heartbeat, watchdog, ротация, doctor,
  удаление autoupdate).
- `bash -n` всех скриптов.
- Установка: оба агента загружены (`launchctl list` → 2 записи), heartbeat свежий,
  `metrics.jsonl` пишется, watchdog при свежем heartbeat молчит.
- `state.json`: `{"epoch":..., "disk_free_mb":13361, "swap_mb":5459, ...}`.
- `CleanMac.app` 2.64.0 пересобран и запущен.

## Пункты 9–13 (сделано)

9. **Дашборд не ест CPU.** 4 fps в фокусе (было 15), 1 fps без фокуса; градиент — слой
   `bg`, пересоздаётся только при resize. `system_profiler` батареи — раз в 5 мин
   (было 25 с), `netstat` — раз в 3 с. Замер: было 34% CPU, стало ~18% в фокусе, 0%
   без фокуса; меню-бар 0%.
10. **Сканы.** Кэш размеров `path+mtime`, сброс после очистки; «Умная очистка» получила
    кнопку «Отмена» (флаг проверяется в цикле).
11. **Память по приложениям.** `parse_ps_procs(group=True)` схлопывает хелперы:
    «Microsoft Edge ×42», суммарный RSS. `stat_procs()` по умолчанию группирует.
12. **Меню-бар в продукте.** `menubar.py` переписан: читает `state.json` (без `top` и
    `system_profiler`), показывает ОЗУ/swap/диск, статус автопилота по heartbeat, паузу,
    «Оптимизировать сейчас», автозапуск (LaunchAgent `com.krylan.cleanmac.menubar`).
    `build_app.sh` собирает `CleanMacMenu.app` (LSUIElement, rumps). Мёртвый `purge` удалён.
13. **Инвентарь LaunchAgent’ов (19, только чтение, ничего не менял):**
    - битый `com.zavod.direct-report.plist` (не читается plist) — кандидат на удаление;
    - не загружены: `com.google.GoogleUpdater.wake`, `com.zavod.autodirect`;
    - рабочие: `com.zavod.watch-email`, `crm-worker-watch`, `ru.konsulcar.*` (3),
      `ru.krylan.yamaps-agent`, `ai.hermes.gateway`, `com.alexandr.proxyharvester`,
      `smartape-tunnel`, `com.krylan.infinity-watchdog`, `homebrew.mxcl.mariadb`,
      `com.apple`-кеystone (2 — от Chrome);
    - наши: `com.macbook.optimizer` + `.watchdog` + меню-бар.
    Отключение чужих агентов без спроса не делал.

## Что осталось (нужно решение)

- **14.** Автоочистка `~/.codex/sessions` старше 30 дней (~13–20 ГБ) — нужно разрешение.
- **15.** Перезагрузка для сброса swap (сейчас 5,9 ГБ) — по команде.
- Пуш/тег v2.64.0 — по команде.

## Файлы

- `autopilot/optimize.sh`, `watchdog.sh`, `ctl.sh`, `install.sh`,
  `com.macbook.optimizer.plist`, `com.macbook.optimizer.watchdog.plist`
- `tests/test_cleanmac.py`, `VERSION`, `CHANGELOG.md`, `README.md`
- `docs/plans/2026-12-10-avtopilot-nadezhnost.md`
