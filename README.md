Личное приложение-расписание: уроки по дням недели, автоматический расчёт перемен, заметки на конкретную дату, виджеты и локальное сохранение.

## Android APK

Каждый push в `main` запускает GitHub Actions и собирает устанавливаемый debug APK. После успешной сборки его можно скачать в разделе **Actions → Android APK → Artifacts**.

Проект Android и все веб-ресурсы приложения находятся в `dayline-android-source.zip.b64`. Это base64-кодированный ZIP; workflow декодирует его и запускает Gradle.

## Технологии

- Android WebView + AndroidX WebKit `WebViewAssetLoader`.
- Локальные HTML/CSS/JavaScript и Android assets: приложение работает офлайн.
- `localStorage` для расписания и настроек.
- Импорт JSON через системный выбор файла; экспорт в `Downloads/DAYLINE` (Android 10+).
- Минимальная версия Android: 6.0 (API 23).
