# Ghost Shell Gram

Лёгкий неофициальный клиент Telegram для Windows и Linux: только переписка (чаты, текст, фото, файлы), без историй, Premium и магазинов стикеров.
Qt 6 (Widgets) + TDLib (библиотека `tdjson` загружается во время работы). Не связан с Telegram FZ-LLC.

- Ключи приложения `api_id` / `api_hash` (у каждого клиента свои, my.telegram.org): при сборке — `-DGSG_API_ID=… -DGSG_API_HASH=…` (секреты репозитория `GM_API_ID`/`GM_API_HASH`), либо файл `api.json` рядом с программой.
- Проверка вида без Telegram: `GhostShellGram --shots <папка>` (подставной Telegram, снимки окна). `--mock` — то же, но интерактивно. Код входа в подставном: 12345 (11111 — потребует пароль `pass`).
- `--selftest-td` — TDLib открывается и отвечает (для сборки).
- Данные: `%APPDATA%\GhostShell\GhostShellGram` / `~/.local/share/GhostShell/GhostShellGram` (база TDLib, настройки прокси).
