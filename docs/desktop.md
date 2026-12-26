# Eye Desktop

[На русском](#установка) · [Download for Windows x64](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-desktop-windows-x64.zip)

Extract the entire Windows ZIP and open `Eye-Desktop.exe`. Keep `_internal` beside the executable. The separate `eye.exe` and `eye-full.exe` downloads are for the terminal.

On macOS, Linux or Windows with Python 3.10+, install the desktop extra and launch it from a terminal. For the optional Rust accelerator, substitute the path to a downloaded platform wheel for the ZIP URL. Choose the wheel for your Python architecture. Qt has its own operating system requirements.

```sh
uv tool install --reinstall "eye-web-cli[desktop] @ https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.5.2.zip"
eye-desktop --lang en
```

On minimal Linux systems, Qt needs a working desktop display and its graphics libraries. If Qt reports `libEGL.so.1` on Ubuntu, the runtime package is `libegl1`.

1. Try **Example**, drag a file or paste HTTP(S) URLs into the left panel and press Enter. Use Ctrl+O to select files. Add up to five sources, each up to 4 MiB. PDFs require a text layer and up to 60 pages. For scans or longer files use the CLI with OCR or a page range.
2. Select one document or **All sources**. Type a focus phrase, drag the budget slider or enter an exact number. Eye reuses the loaded text. The count includes source labels. Very small budgets can omit entire sources. Check the warning before copying.
3. **Copy for AI** (Ctrl+Shift+C) copies the current cited text, including changes when selected. It does not open a chat or send data. The clipboard is shared with other applications. First use of token counting downloads the vocabulary.
4. Select a single source and click **Changes**, then **Save snapshot** on the first visit. Use **Reload** (F5) to fetch the latest version. Compare it with the last saved text. Green + marks additions and red − marks deletions. Use **Full** if entries are omitted. Save only after review. **Context** exits without saving. The example uses two sample versions and never writes snapshots.

Changes are checked on demand. Only snapshots you accept persist. The CLI and desktop use the same [snapshot rules](changes.md) for identical inputs and reading options. New local snapshots contain extracted text. The desktop does not run page scripts or call model providers.

## Terminal

```sh
eye -i --demo
eye -i --changes https://example.org
eye --batch "first report.pdf" notes.txt https://example.org --budget 2000 --copy
```

In the reader, drag the lower bar, use Alt+minus or Alt+equals, or set a limit through F3. F9 or `/changes` compares the loaded source. Use `/accept` to save, `/context` to exit and Ctrl+Y or `/copy` to copy the text. Reopen the URL to fetch it again. Noninteractive `--changes` still advances a complete comparison automatically.

Terminal applications receive dropped paths as text when supported by the host. Paste several links on separate lines in the full-screen reader or enter `/batch "path with spaces.pdf" https://example.org`. Press Enter to read. In plain mode use `/budget 8000`, `/changes`, `/accept` and `/copy`. Copying in a terminal needs an available system clipboard backend. The one-shot `--copy` option preserves normal output, including JSON when requested.

## Установка

**Windows x64.** Распакуйте весь архив [Eye Desktop](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-desktop-windows-x64.zip). Запустите `Eye-Desktop.exe`. Рядом с ним должна остаться папка `_internal`.

**macOS, Linux и Windows с Python 3.10+.** Выполните команду установки из начала страницы. Запустите `eye-desktop --lang ru` или `eye --desktop --lang ru`. Для ускорения на Rust можно установить пакет своей архитектуры из релиза с опцией `[desktop]`.

- Перетащите до пяти документов или ссылок. Ссылки можно вставить в поле слева и нажать Enter. Файлы можно выбрать через Ctrl+O. Предел на один источник — 4 МиБ. Для PDF нужен текстовый слой, до 60 страниц. Для сканов используйте OCR в CLI.
- Выберите один источник или все сразу. Введите тему и подберите объём ползунком либо задайте число вручную. При первом подсчёте токенов Eye скачает словарь. Дальше при движении ползунка страница повторно не загружается.
- Кнопка **В буфер для ИИ** копирует текущий текст вместе с источниками. Если бюджет мал, проверьте предупреждение о пропущенных источниках. Никаких запросов к модели Desktop не отправляет.
- Откройте один источник, нажмите **Изменения** и сохраните первый снимок. В следующий раз откройте тот же адрес или нажмите **Обновить**. Зелёным отмечены добавления, красным — удаления. Если часть правок скрыта, нажмите **Всё** перед сохранением. Для выхода без записи откройте **Контекст**. Сравнение запускается вручную. Встроенный пример не пишет снимки на диск.
- В терминале перетащите нижний ползунок, нажмите F3 для точного лимита, F9 для сравнения и Ctrl+Y для копирования. Команда `/accept` сохраняет новую версию, `/context` выходит без сохранения. В режиме `--plain` доступны `/budget 8000`, `/changes` и `/copy`. Если терминал не передаёт перетащенные пути, используйте `/batch "файл с пробелами.pdf" https://example.org`.
