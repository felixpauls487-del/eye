# Eye Desktop

[На русском](#установка) · [Download for Windows x64](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-desktop-windows-x64.zip)

Extract the entire Windows ZIP and open `Eye-Desktop.exe`. Keep `_internal` beside the executable. The separate `eye.exe` and `eye-full.exe` downloads are for the terminal.

On macOS, Linux or Windows with Python 3.10+, install the desktop extra and launch it from a terminal. Qt has its own operating system requirements.

```sh
uv tool install --reinstall "eye-web-cli[desktop]"
eye-desktop --lang en
```

On minimal Linux systems, Qt needs a working desktop display and its graphics libraries. If Qt reports `libEGL.so.1` on Ubuntu, the runtime package is `libegl1`.

The narrow menu on the left switches between five sections. The bar at the top works everywhere.

While Eye loads, it shows a sleeping eye and the progress. Then the eye opens and colors the window. A click skips this. If animations are off in Windows, Eye opens the window as soon as it is ready.

**Start.** Three buttons cover the common tasks. **Find an answer** puts the cursor into the top bar for your question. **Shorten a page or file** asks for a link or a file. **Connect eye to my AI** opens the settings of Claude Code, Cursor and VS Code. The examples below them go to the top bar, where Enter opens them. **Tokens saved** appears after the first text for an AI. It counts copies from the reading page, the terminal and answers to connected programs, not the sample or the desk, and stays on this computer.

**Simple view and view for experts.** Eye starts in the simple view. Switch in Settings or with Ctrl+K. The view for experts adds the exact token budget with its slider, and a start page with short addresses such as `docs:` and `pypi:`. Everything else is the same in both.

**Search.** Type a query and pick a provider next to it, or leave **Auto**. Press Space to mark up to five results and Enter to open them. A page that fails to open keeps its search snippet. When DuckDuckGo does not help, Eye offers to [search the whole web](readers.md#the-whole-web-without-duckduckgo) with Keenable. It first shows what this service receives and keeps. The switch is in Settings. **Links** on the reading page lists the outgoing links in the same view. Back and Forward (Alt+Left, Alt+Right) return to the last ten screens without another request.

**Documentation.** Type `docs:` and pick a site from the list, then add your words, such as `docs:react.dev hooks`. Eye finds the matching pages in the site's own [list](readers.md#documentation-sites) and shows them like search results. Any site with an `llms.txt` works, not only those in the list. Without words you get all its pages.

**Read.** Paste links, `gh:owner/repo`, `yt:VIDEO_ID`, `r:Python`, `pypi:httpx`, `npm:zod`, `crate:serde` or a file path into the top bar, press Ctrl+O, or drop files anywhere in the window. Up to five sources stay open, each up to 4 MiB. Results opened from a search replace them, everything else is added.

- Choose how much text the AI gets: **Short** (up to 500 tokens), **Medium** (2,000), **Detailed** (8,000) or **Everything**. Point at the size next to it for the number of tokens.
- In the view for experts, drag the budget slider, type a number or choose **Auto**, 2k, 4k, 8k or **Full**. The count includes source labels. Very small budgets can omit entire sources. Check the warning before copying. First use of token counting downloads the vocabulary.
- Type a focus phrase to rank passages by topic. Ctrl+F finds exact text in what is shown.
- **Copy for AI** (Ctrl+Shift+C) copies the current cited text, including changes when selected. It does not open a chat or send data. The clipboard is shared with other applications. Ctrl+S saves the same text as .md, .txt or .json with the fields of `eye --json`.
- **Reading options** reads one source again with a PDF page range, scan recognition or its own scripts. Recognition and scripts need the `ocr` and `render` [extras](readers.md#optional-features). The Windows ZIP does not include them.
- Select one source and choose **Changes** (F9), then **Save snapshot** on the first visit. **Reload** (F5) fetches the latest version. Green + marks additions and red − marks deletions. Use **Everything** or **Full** if entries are omitted. Save only after review. If a source cannot be reloaded, Eye keeps the earlier text, marks its tab and does not let you save it as a new snapshot.

**Desk.** Pin the current text with Ctrl+D and add your own notes, up to 20 items. Describe a task and click **Prepare** to build a prompt with sources. This happens on your computer.

**AI.** Choose one of the [profiles](workbench.md#connect-a-profile), enter a model ID and, if the profile needs one, a key. The key stays in memory until you close the window. **About materials** asks one question about the desk, or about the open text when the desk is empty. **Conversation** sends the desk with the last three exchanges. Enter opens a preview with the exact text and address. Only **Send** (Ctrl+G) contacts the provider. After an error your question returns to the field, and nothing is sent again by itself.

**Settings.** Choose a dark or light theme, the language, the view and the number of search results. On Windows you can turn on quiet sounds for clicks and for the start. Eye remembers them in `desktop.json` next to the snapshots.

**Connect to AI programs**, also in Settings, lets Claude Code, Cursor or VS Code search and read pages with eye themselves. Other settings of the program stay, and the previous file is saved as `mcp.json.bak`. For any other program copy the entry and paste it into its MCP settings. In the Windows ZIP the entry starts `Eye-Desktop.exe --mcp`, which opens no window. Connect again after moving the folder. [What the tools can do](agents.md).

Press Ctrl+K for a list of all commands. It also understands the terminal names, such as `/links` or `/source wiki`.

Changes are checked on demand. Only snapshots you accept persist. The CLI and desktop use the same [snapshot rules](changes.md) for identical inputs and reading options. Snapshots contain extracted text. Scripting remains in the `eye` command.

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

- **Запуск.** Пока Eye загружается, на экране спящий глаз и проценты. Потом глаз открывается, и окно окрашивается. Щелчок пропускает это. Если в Windows отключены эффекты анимации, окно откроется сразу после загрузки.
- **Начало.** Три кнопки для частых задач. «Найти ответ» ставит курсор в верхнюю строку, «Сократить страницу или файл» просит ссылку или файл, «Подключить к моему ИИ» открывает настройки Claude Code, Cursor и VS Code. Примеры под ними попадают в верхнюю строку, Enter их откроет. Число «Сэкономлено токенов» появится после первого текста для ИИ. В него входят копии со страницы чтения, из терминала и ответы подключённым программам, но не пример и не стол. Оно хранится только на этом компьютере.
- **Простой вид и вид для опытных.** Сначала включён простой. Переключить его можно в настройках или через Ctrl+K. Вид для опытных добавляет точный бюджет токенов с ползунком и начальную страницу с короткими адресами вроде `docs:` и `pypi:`. Всё остальное одинаково.
- **Поиск.** Введите запрос в верхней строке, рядом выберите источник или оставьте **Авто**. Пробел отмечает до пяти результатов, Enter открывает. Если DuckDuckGo не помог, Eye предложит искать по всему интернету через Keenable и сначала покажет, что этот сервис получает и хранит. Переключатель есть в настройках. Кнопки «Назад» и «Вперёд» возвращают к десяти последним экранам без повторной загрузки.
- **Документация.** Введите `docs:`, выберите сайт из списка и допишите вопрос, например `docs:react.dev hooks`. Eye найдёт подходящие страницы в собственном списке сайта и покажет их как результаты поиска. Подойдёт любой сайт с файлом `llms.txt`, не только из списка. Без вопроса откроются все его страницы.
- **Чтение.** Вставьте в ту же строку ссылки, `gh:владелец/репозиторий`, `yt:ID`, `r:Python`, `pypi:httpx`, `npm:zod`, `crate:serde` или путь к файлу. Файлы можно выбрать через Ctrl+O или бросить в любое место окна. Одновременно открыто до пяти источников, каждый до 4 МиБ. Результаты поиска заменяют открытые источники, всё остальное добавляется.
- **Сколько текста отдать ИИ.** Выберите **Коротко** (до 500 токенов), **Средне** (2000), **Подробно** (8000) или **Всё**. Наведите курсор на размер рядом, чтобы увидеть число токенов.
- **Бюджет** в виде для опытных. Подберите объём ползунком, числом или кнопками **Авто**, 2k, 4k, 8k и **Всё**. При первом подсчёте токенов Eye скачает словарь. Если бюджет мал, проверьте предупреждение о пропущенных источниках.
- **В буфер для ИИ** (Ctrl+Shift+C) копирует текст вместе с источниками и никуда его не отправляет. Ctrl+S сохраняет его в .md, .txt или .json.
- **Параметры чтения** открывают источник заново: с диапазоном страниц PDF, распознаванием скана или запуском скриптов страницы. Для распознавания и скриптов нужны [дополнения](readers.md#optional-features) `ocr` и `render`. В архив для Windows они не входят.
- **Изменения** (F9). Выберите один источник и сохраните первый снимок. В следующий раз откройте тот же адрес или нажмите F5. Зелёным отмечены добавления, красным — удаления. Если часть правок скрыта, нажмите **Всё** перед сохранением. Если источник не обновился, останется прежний текст с пометкой, а сохранить его как новый снимок нельзя.
- **Стол.** Ctrl+D закрепляет текущий текст, ниже можно добавить заметки. Опишите задачу и нажмите **Собрать**, чтобы получить задание с источниками. Всё происходит на компьютере.
- **ИИ.** Выберите [профиль](workbench.md#настройка), укажите ID модели и при необходимости ключ. Он хранится в памяти до закрытия окна. Enter показывает точный текст запроса и адрес. Запрос уходит только по кнопке **Отправить** (Ctrl+G). После ошибки вопрос возвращается в поле, повторной отправки нет.
- **Подключение к ИИ** находится в настройках. Claude Code, Cursor и VS Code смогут сами искать и читать страницы через eye. Остальные настройки программы сохранятся, прежний файл останется рядом как `mcp.json.bak`. Для другой программы скопируйте запись и вставьте в её настройки MCP. В архиве для Windows запись запускает `Eye-Desktop.exe --mcp`, окно при этом не открывается. Если перенесли папку, подключите заново.
- **Настройки.** Тёмная или светлая тема, язык, вид и число результатов. На Windows можно включить тихие звуки кликов и запуска. Ctrl+K открывает список всех команд, в нём работают и названия из терминала, например `/links`.
- В терминале перетащите нижний ползунок, нажмите F3 для точного лимита, F9 для сравнения и Ctrl+Y для копирования. Команда `/accept` сохраняет новую версию, `/context` выходит без сохранения. В режиме `--plain` доступны `/budget 8000`, `/changes` и `/copy`. Если терминал не передаёт перетащенные пути, используйте `/batch "файл с пробелами.pdf" https://example.org`.
