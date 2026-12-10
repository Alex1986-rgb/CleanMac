# Автопилот сам освобождает место на диске

Дата: 10.12.2026 · Проект: CleanMac · Версия: 2.62.0

## Что сделано

- Диагноз: внутренний диск заполнен под ноль (свободно 237 МБ), swap 16,9 ГБ из 17,4 —
  тормоза. Автопилот `com.macbook.optimizer` заметил это в 01:16 и только предупредил.
- Ручная разгрузка: `brew cleanup -s` (~4,5 ГБ) + `~/.cache` (1,2 ГБ).
- `autopilot/optimize.sh`: при свободном месте ниже `DISK_ACT_MB` (3 ГБ) автопилот сам чистит
  `brew cleanup -s`, кэши npm / bun / uv / pip и логи старше 14 дней. Пауза — 6 часов,
  замок `.disk_cleanup.lock`, уведомление с фактически освобождённым объёмом.
- Свободное место считается на `/System/Volumes/Data` (раньше `df -m /` показывал корневой снимок).
- Выключатель: галочка в «Автопилоте» или файл `~/mac-optimizer/disk_cleanup.off` (по умолчанию включено).
- Починено падение приложения на старте: `chromium_caches()` падал с PermissionError, если у
  процесса нет Full Disk Access к папке Chrome. Теперь просто пропускает профили.
- Версия 2.62.0 в четырёх местах: `VERSION`, `CleanMac.py`, CHANGELOG, бейдж README.
- Тест `test_guard_only_warns` заменён на `test_guard_only_clears_rebuildable_caches`
  (новый контракт: только кеши, никаких `rm -rf` и пользовательских папок) + тест на cooldown.

## Проверки

- `py_compile CleanMac.py` — OK, `bash -n autopilot/optimize.sh` — OK.
- Тесты: 245/245 OK (в изолированном HOME; локально импорт упирается в TCC — окружающая среда).
- `autopilot/install.sh` разложил файлы, агент `com.macbook.optimizer` зарегистрирован.
- Живой прогон с `DISK_ACT_MB=999999`: журнал «💾 Диск: 3925M … чищу восстанавливаемые кеши»,
  «Освобождено ~6M кешей», уведомление отправлено.
- Приложение запущено, окно открыто.

## Приложение как нормальное .app

- `build_app.sh` переписан: PyInstaller + Python 3.13 + Tk 9, исходники и `autopilot/`
  внутри бандла, правка `Info.plist` (имя, версия), ad-hoc подпись.
- Установлено `~/Applications/CleanMac.app` (27 МБ, версия 2.62.0). В Dock и Launchpad
  называется **CleanMac**, своя иконка, окно открывается сразу.
- Процесс проверен: `/Users/alexandr/Applications/CleanMac.app/Contents/MacOS/CleanMac`,
  одно окно «CleanMac».
- `.scratchpad/` добавлен в `.gitignore` (там venv сборки и артефакты).

## Что осталось

- Свободно ~3,9 ГБ при пороге 5 ГБ — запас маленький. Главные кандидаты: `~/.codex/sessions`
  13 ГБ, `~/projects/gost-draft-svod/projects` 22 ГБ, `.git` в `zavod-red-preview` 16 ГБ.
  Пользователь разрешил удалить только `~/.cache`.
- Swap 14,9 ГБ остаётся до перезагрузки.

## От Александра нужно

- Решить, что из крупного можно удалить или перенести (Codex-сессии / старые проекты).
- Для сброса swap — перезагрузка (по команде).

## Файлы

- `autopilot/optimize.sh`
- `CleanMac.py`
- `tests/test_cleanmac.py`
- `CHANGELOG.md`, `README.md`, `VERSION`
- `docs/plans/2026-12-10-avtopilot-osvobozhdaet-disk.md`
