# Scoop bucket (clashssd/scoop-amt)

Будущий bucket: создать репозиторий `github.com/clashssd/scoop-amt` (public),
в корень положить `bucket/amt.json` (см. `../scoop/amt.json`), затем PR в
`clashssd/scoop-amt` + запрос на добавление в scoop extras (по желанию).

`amt.json`:
- `url` → setup exe из GitHub Release.
- `bin` → имя исполняемого файла после установки NSIS (сейчас `AMT Chat.exe`;
  сверить с `package.json` `productName: "AMT Chat"` и NSIS-инсталлятором).
- `checkver` → auto-follow тегам GitHub.

> После изменения имени exe/URL в релизе — обновить `url`/`bin`.
