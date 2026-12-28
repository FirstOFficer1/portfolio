# OFficer — портфолио и сайт OFficerYT

Личная визитка и официальная страница музыкального проекта OFficerYT.

Сайт: https://firstofficer1.github.io/portfolio/

## Структура

- `index.html`, `look.css` — главная страница портфолио
- `music/index.html` — страница музыкального проекта OFficerYT
- `music/releases.json` — каталог релизов (источник данных для статического рендера и клиентской догрузки)
- `music/covers/` — локальные обложки релизов
- `scripts/sync_releases.py` — скрипт синхронизации релизов (только стандартная библиотека Python 3)
- `.github/workflows/sync-releases.yml` — ежедневное обновление каталога и HTML через GitHub Actions
- `404.html` — страница ошибки для GitHub Pages
- `og-image.png` — превью для ссылок в соцсетях и мессенджерах

## Автообновление релизов

Workflow запускается каждый день в `06:00 UTC` (или вручную через вкладку Actions → `Sync OFficerYT releases` → `Run workflow`). Скрипт опрашивает:

1. Apple Music / iTunes Lookup API
2. Deezer Public API
3. Spotify Embed

Найденные релизы сопоставляются с записями в `music/releases.json` по `sourceIds` и нормализованному названию. При совпадении:

- пользовательские описания (`description`) и ручные прямые ссылки (например, конкретный трек в Яндекс Музыке) сохраняются;
- треки со статусом `upcoming` автоматически переводятся в `published`, когда появляются на площадках;
- отсутствующие обложки скачиваются в `music/covers/<id>.jpg`;
- обновляются помеченные блоки в `music/index.html` (`HERO_COVER`, `RELEASES`), `og:image` и карточка музыки на главной (`LATEST_MUSIC`).

Кроме того, `music/index.html` при открытии в браузере аккуратно проверяет iTunes Lookup API и подставляет новый релиз ещё до следующего запуска workflow.

## Ручное редактирование

Чтобы добавить описание трека, черновик грядущего релиза (`"status": "upcoming"`) или прямую ссылку на Яндекс Музыку, отредактируйте `music/releases.json` и запустите:

```bash
python3 scripts/sync_releases.py
```

Скрипт идемпотентен: при отсутствии изменений файлы и поле `updatedAt` не переписываются.
