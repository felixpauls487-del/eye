"""Error wording for the desktop and the Russian terminal. The desktop never shows flags."""

import re

# Pattern, English and Russian. English is empty where the original text already fits.
# Reports can join several notes, so every pattern replaces its own part of the text.
RULES = tuple(
    (re.compile(pattern), en, ru)
    for pattern, en, ru in (
        # Network
        (
            r"Use a public HTTP\(S\) URL without credentials on port 80 or 443",
            "",
            "Нужна публичная ссылка HTTP(S) без логина и пароля, порт 80 или 443",
        ),
        (
            r"eye opens public sites only, not addresses inside a private network",
            "",
            "eye открывает только публичные сайты, а не адреса внутри частной сети",
        ),
        (r"No public address found", "", "Публичный адрес не найден"),
        (
            r"Almost no text this time\. The site may check for robots\. "
            r"The snapshot is unchanged, try again later",
            "",
            "В этот раз текста почти нет. Возможно, сайт проверяет, не робот ли вы. "
            "Снимок не изменён, попробуйте позже",
        ),
        (
            r"If the page is this short now, delete (.+)",
            "",
            r"Если страница теперь такая короткая, удалите \1",
        ),
        (r"DuckDuckGo unavailable", "", "DuckDuckGo недоступен"),
        (r"(\S+) returned HTTP (\d+)", "", r"\1 ответил ошибкой HTTP \2"),
        (
            r"The site does not show this page to programs",
            "The site does not show this page to programs. Open it in a browser",
            "Сайт не показывает эту страницу программам. Откройте её в браузере",
        ),
        (r"There is no such page", "", "Такой страницы нет"),
        (r"Too many requests, try again later", "", "Слишком много запросов, попробуйте позже"),
        (r"The site has a problem, try again later", "", "На сайте неполадки, попробуйте позже"),
        (
            r"Cannot find the site (\S+)\. Check the address and your internet connection",
            "",
            r"Сайт \1 не найден. Проверьте адрес и подключение к интернету",
        ),
        (
            r"The certificate of (\S+) is not valid, so eye did not open the site",
            "",
            r"У \1 недействительный сертификат безопасности, поэтому eye не открыл сайт",
        ),
        (
            r"(\S+) did not answer in time\. Try again later",
            "",
            r"\1 не ответил вовремя. Попробуйте позже",
        ),
        (
            r"Cannot connect to (\S+)\. Check your internet connection or try later",
            "",
            r"Не удалось подключиться к \1. Проверьте интернет или попробуйте позже",
        ),
        (
            r"eye reads pages, text and PDF, but this is (\S+)",
            "",
            r"eye читает страницы, тексты и PDF, а по этой ссылке \1",
        ),
        (r"Response exceeds 4 MiB", "", "Страница больше 4 МиБ"),
        (r"Could not read (\S+) \((\w+)\)", "", r"Не удалось прочитать \1 (\2)"),
        (r"Too many redirects", "", "Слишком много перенаправлений"),
        (r"Expected JSON from the provider", "", "Источник прислал неожиданный ответ"),
        (r"Unexpected API host", "", "Неожиданный адрес API"),
        (r"Refusing API redirect", "", "API перенаправляет на другой адрес. Запрос остановлен"),
        # PDF and files
        (
            r"PDF has (\d+) pages\. Select up to (\d+) with --pages 1-\d+",
            r"This PDF has \1 pages. Choose up to \2 of them in Reading options",
            r"В PDF страниц: \1. Выберите не больше \2 в параметрах чтения",
        ),
        (
            r"Use --pages 3 or --pages 2-6",
            "Enter pages as 3 or 2-6",
            "Укажите страницы в виде 3 или 2-6",
        ),
        (
            r"Choose 1–(\d+) consecutive pages, starting at page 1 or later",
            "",
            r"Выберите от 1 до \1 страниц подряд, начиная с первой или позже",
        ),
        (r"This PDF needs a password", "", "Этот PDF открывается только по паролю"),
        (
            r"eye cannot read this kind of protected PDF\. Print it to a new PDF",
            "",
            "eye не читает PDF с такой защитой. Напечатайте его в новый PDF",
        ),
        (
            r"Too much PDF text\. Choose fewer pages with --pages",
            "Too much PDF text. Choose fewer pages in Reading options",
            "В PDF слишком много текста. Выберите меньше страниц в параметрах чтения",
        ),
        (
            r"Could not parse PDF\. Try a PDF with a readable text layer",
            "",
            "Не удалось разобрать PDF. Нужен файл с текстовым слоем",
        ),
        (
            r"No PDF text found\. Scanned pages need OCR first",
            "No PDF text found. Turn on scan recognition in Reading options",
            "В PDF нет текста. Для скана включите распознавание в параметрах чтения",
        ),
        (r"No PDF text found", "", "В PDF нет текста"),
        (
            r"--pages only applies to PDFs",
            "A page range only applies to PDFs",
            "Диапазон страниц работает только для PDF",
        ),
        (r"Cannot parse XML feed", "", "Не удалось разобрать ленту"),
        (
            r"No readable text\. Try a static page or pipe text into eye -",
            "No readable text. The page may need JavaScript",
            "На странице нет текста. Возможно, ей нужен JavaScript",
        ),
        (
            r"Almost no text found\. The page may need JavaScript\. Try --render",
            "Almost no text found. Try running page scripts in Reading options",
            "Текста почти нет. Попробуйте запуск скриптов в параметрах чтения",
        ),
        (r"Input exceeds 4 MiB", "The file exceeds 4 MiB", "Файл больше 4 МиБ"),
        (
            r"Expected UTF-8 text, HTML, a feed or a text PDF",
            "",
            "Нужен текст в UTF-8, HTML, лента или PDF с текстом",
        ),
        (
            r"Expected a local file\. Check the path after --file",
            "File not found",
            "Файл не найден",
        ),
        (r"Cannot read local file \((\w+)\)", "", r"Не удалось прочитать файл (\1)"),
        (r"Cannot read PDF file", "", "Не удалось прочитать PDF"),
        # Inputs
        (
            r"Open up to five files or URLs together",
            "",
            "Одновременно можно открыть до пяти файлов и ссылок",
        ),
        (r"Quote each path containing spaces", "", "Возьмите в кавычки путь с пробелами"),
        (r"Invalid input", "", "Некорректный ввод"),
        (
            r"Paste HTTP\(S\) URLs, or drop files from your file manager",
            "Paste HTTP(S) links or drop files",
            "Вставьте ссылки HTTP(S) или перетащите файлы",
        ),
        (r"Invalid file URL", "", "Некорректный адрес файла"),
        (r"Expected a local file URL", "", "Нужен файл на этом компьютере"),
        (r"Use HTTP\(S\) or local files only", "", "Подходят только ссылки HTTP(S) и файлы"),
        (
            r"Choose text, a feed, HTML or a text PDF",
            "",
            "Подходят текст, лента, HTML и PDF с текстом",
        ),
        (r"Drop files or web links", "", "Перетащите файлы или ссылки"),
        (r"Choose a source", "", "Выберите источник"),
        (
            r"Use yt:VIDEO_ID with an 11-character ID",
            "",
            "Нужен адрес yt:ID, где ID из 11 символов",
        ),
        (r"Use r:subreddit", "", "Нужен адрес вида r:Python"),
        (
            r"Use pypi:httpx, npm:zod or crate:serde",
            "",
            "Нужен адрес вида pypi:httpx, npm:zod или crate:serde",
        ),
        (r"Package not found: (.+)", "", r"Пакет не найден: \1"),
        # Connecting AI programs
        (
            r"(.+) is not plain JSON, for example because of comments, so eye did not change it\. "
            r"Repeat the command with --print and add the entry by hand",
            r"\1 has comments or a mistake in it, so eye did not change it. "
            r"Copy the entry for another program and add it by hand",
            r"В файле \1 есть комментарии или ошибка, поэтому eye его не изменил. "
            r"Скопируйте запись для другой программы и добавьте её вручную",
        ),
        (
            r"(.+) has an unexpected shape, so eye did not change it",
            "",
            r"Файл \1 устроен необычно, поэтому eye его не изменил",
        ),
        (
            r"Claude Code is not on PATH\. Install it, then run: .+",
            "Claude Code was not found on this computer. Install it and try again",
            "Claude Code не найден на этом компьютере. Установите его и повторите",
        ),
        (r"Claude Code did not add eye: (.+)", "", r"Claude Code не добавил eye: \1"),
        (r"Could not connect eye \((\w+)\): (.+)", "", r"Не удалось подключить eye (\1): \2"),
        (
            r"Use docs:react\.dev for the list of pages, or docs:react\.dev useEffect to read one",
            "",
            "Нужен адрес вида docs:react.dev, а чтобы найти страницу, docs:react.dev useEffect",
        ),
        (
            r"(\S+) has no llms\.txt, so eye cannot find its pages\. Use a search",
            "",
            r"На сайте \1 нет списка страниц llms.txt. Воспользуйтесь поиском",
        ),
        (
            r"No page in (\S+) matches these words\.",
            "",
            r"В списке \1 нет страницы с такими словами.",
        ),
        (r"Try its other lists: ", "", "На сайте есть другие списки: "),
        (r"These pages do not mention: (.+)", "", r"На этих страницах нет слов: \1"),
        (r"This file has (\d+) lines", "", r"Строк в файле: \1"),
        (r"This file is empty", "", "Файл пуст"),
        (
            r"Stack Overflow refused the request, probably its daily limit\. Try again later",
            "",
            "Stack Overflow отклонил запрос. Возможно, исчерпан дневной лимит. Попробуйте позже",
        ),
        (
            r"This question does not exist or was deleted",
            "",
            "Такого вопроса нет, или его удалили",
        ),
        (r"This answer does not exist or was deleted", "", "Такого ответа нет, или его удалили"),
        (
            r"Nothing on the page matches the focus",
            "",
            "На странице ничего не найдено по теме",
        ),
        (
            r"Changes are not available\. Showing the description only\.",
            "",
            "Изменения недоступны. Показано только описание.",
        ),
        (r"Use gh:owner/repository", "", "Нужен адрес вида gh:владелец/репозиторий"),
        (r"Enter a search query", "", "Введите запрос"),
        # Search and social pages
        (
            r"Set BRAVE_SEARCH_API_KEY or choose --source auto",
            "Brave Search needs BRAVE_SEARCH_API_KEY in the environment",
            "Для Brave Search задайте переменную окружения BRAVE_SEARCH_API_KEY",
        ),
        (
            r"Using documentation, Stack Overflow, MDN, Wikipedia, Hacker News and GitHub",
            "",
            "Ищу в документации, Stack Overflow, MDN, Википедии, Hacker News и GitHub",
        ),
        (
            r"No source answers\. Check your internet connection",
            "",
            "Ни один источник не отвечает. Проверьте подключение к интернету",
        ),
        (r"Nothing found\. Try other words", "", "Ничего не найдено. Попробуйте другие слова"),
        (r"Using Keenable", "", "Использую Keenable"),
        (r"Keenable did not answer", "", "Keenable тоже не ответил"),
        (
            r"To search the whole web, turn on Keenable: eye --keenable on",
            "To search the whole web, turn on Keenable in Settings",
            "Чтобы искать по всему интернету, включите Keenable в настройках",
        ),
        (
            r"Cannot save the choice\. Check EYE_STATE_DIR",
            "",
            "Не удалось сохранить выбор. Проверьте папку в EYE_STATE_DIR",
        ),
        (r"DuckDuckGo did not answer a moment ago", "", "DuckDuckGo недавно не ответил"),
        (r"DuckDuckGo is slow", "", "DuckDuckGo отвечает слишком медленно"),
        (
            r"Name a technology, such as react hooks, or type docs:SITE and your words",
            "",
            "Назовите технологию, например react hooks, или введите docs:САЙТ и свой вопрос",
        ),
        (
            r"Using Wikipedia, GitHub, Hacker News and Wiby",
            "",
            "Ищу в Википедии, GitHub, Hacker News и Wiby",
        ),
        (r"(\w[\w-]*): no results", "", r"\1: ничего не найдено"),
        (
            r"(\w[\w-]*): invalid provider response",
            "",
            r"\1: источник прислал неожиданный ответ",
        ),
        (r"Reddit unavailable", "", "Reddit недоступен"),
        (
            r"Only (?:Reddit )?links indexed by Hacker News are shown\.",
            "",
            "Показаны только ссылки, сохранённые в Hacker News.",
        ),
        (r"\(kept search snippet\)", "", "(оставлено описание из поиска)"),
        (
            r"Expected an 11-character YouTube video ID",
            "",
            "Нужен ID видео YouTube из 11 символов",
        ),
        (
            r"No public captions returned\. Showing YouTube metadata only\.",
            "",
            "Открытых субтитров нет. Показано только описание видео.",
        ),
        (r"Reddit returned no public posts", "", "На Reddit нет открытых записей"),
        (r"Unrecognized public page format", "", "Незнакомый формат страницы"),
        (
            r"No outgoing links found\. Read an HTML page or feed first",
            "No outgoing links on this page",
            "На странице нет ссылок",
        ),
        # Selection and snapshots
        (
            r"(\d+) source\(s\) omitted to fit budget",
            r"Sources that did not fit: \1. Choose more text",
            r"Не поместилось источников: \1. Выберите больше текста",
        ),
        (
            r"Budget too small for a source citation\. Increase --budget",
            "Not even one citation fits into this amount of text. Choose more",
            "В такой объём не помещается даже одна цитата. Выберите больше текста",
        ),
        (
            r"Budget too small for (?:the change summary|whole changes)\. Increase --budget",
            "The changes do not fit into this amount of text. Choose more",
            "Изменения не помещаются в такой объём. Выберите больше текста",
        ),
        (
            r"Incomplete comparison\. Use /full or increase the budget\.",
            "Some changes are hidden. Choose Full to see and save them all",
            "Часть изменений скрыта. Нажмите «Всё», чтобы увидеть их и сохранить снимок",
        ),
        (
            r"Cannot load cl100k_base\. Connect once to download the tokenizer\.",
            "Connect to the internet once to download the token vocabulary",
            "Подключитесь к интернету: при первом запуске скачивается словарь токенов",
        ),
        (
            r"Review all changes before saving the snapshot",
            "",
            "Просмотрите все изменения перед сохранением снимка",
        ),
        (r"No snapshot for this source", "", "Для этого источника снимков нет"),
        (
            r"The snapshot has changed\. Review again before saving",
            "",
            "Снимок изменился в другом окне. Откройте сравнение ещё раз",
        ),
        (r"Could not save the snapshot", "", "Не удалось сохранить снимок"),
        (r"Unreadable baseline at (.+)", r"Unreadable snapshot at \1", r"Снимок не читается: \1"),
        (
            r"Cannot store baseline\. Check EYE_STATE_DIR",
            "Cannot write to the snapshot folder",
            "Нет доступа к папке снимков",
        ),
        (
            r"Open one direct URL or local file to compare versions",
            "Select one source to compare versions",
            "Для сравнения выберите один источник",
        ),
        (
            r"Sample comparison",
            "This is a sample comparison. It never writes a snapshot",
            "Это пример сравнения. Снимок при нём не сохраняется",
        ),
        # Scans and scripts
        (
            r"OCR needs the Python package with the ocr extra\. See README",
            "Scan recognition needs the ocr extra",
            "Для распознавания нужен пакет с дополнением ocr",
        ),
        (r"Use --ocr on a PDF", "Only a PDF can be recognized", "Распознать можно только PDF"),
        (
            r"OCR reads up to 10 pages\. Choose a range with --pages",
            "Up to 10 pages can be recognized at a time. Enter a range",
            "За раз распознаётся до 10 страниц. Укажите диапазон",
        ),
        (
            r"OCR failed\. Check the PDF, language data and TESSDATA_PREFIX",
            "Recognition failed. Check the PDF and the connection for the first download",
            "Распознать не удалось. Проверьте PDF и связь: при первом запуске скачивается модель",
        ),
        (r"OCR found no readable text", "", "Распознавание не нашло текста"),
        (
            r"OCR can misread words and numbers\.",
            "",
            "При распознавании возможны ошибки в словах и числах.",
        ),
        (
            r"Unrecognized OCR model\. Set TESSDATA_PREFIX to your local tessdata folder",
            "",
            "Скачанная модель не прошла проверку. Укажите свою папку tessdata в TESSDATA_PREFIX",
        ),
        (
            r"Rendering needs the Python package with the render extra\. See README",
            "Running page scripts needs the render extra",
            "Для запуска скриптов нужен пакет с дополнением render",
        ),
        (
            r"--render requires an HTML page",
            "Only an HTML page can run scripts",
            "Скрипты есть только у HTML-страниц",
        ),
        (
            r"Rendering failed\. Check Chromium installation or read the static URL",
            "The page did not load with scripts. Check Chromium or read it without them",
            "Страница со скриптами не открылась. Проверьте Chromium или читайте без скриптов",
        ),
        (r"Rendered HTML exceeds 4 MiB", "", "Страница после запуска скриптов больше 4 МиБ"),
        # Desk and agents
        (r"Already on desk", "Already on the desk", "Это уже на столе"),
        (r"Nothing to add", "", "Нечего добавить"),
        (
            r"Desk limit · 20 items or 200,000 characters",
            "The desk is full: 20 items or 200,000 characters",
            "Стол заполнен: до 20 материалов и 200 000 символов",
        ),
        (
            r"Invalid agents\.json\. Check names, URL, model and key_env in the agent guide",
            "",
            "Ошибка в agents.json. Проверьте имена, адреса, модели и key_env",
        ),
        (r"Unknown agent\. Try eye --agents", "Unknown profile", "Нет такого профиля"),
        (
            r"Use a non-empty key without whitespace or control characters",
            "Enter a key without spaces",
            "Введите ключ без пробелов",
        ),
        (
            r"Agent input exceeds 4 MiB\. Reduce the context first\.",
            "The request exceeds 4 MiB. Use less material",
            "Запрос больше 4 МиБ. Уменьшите объём материалов",
        ),
        (
            r"Agent input contains invalid Unicode",
            "The request contains invalid characters",
            "В запросе есть недопустимые символы",
        ),
        (r"response exceeds 4 MiB", "", "ответ больше 4 МиБ"),
        (r"timeout · request not retried", "", "нет ответа вовремя, повторно не отправлялось"),
        (r"connection failed \((\w+)\)", "", r"нет соединения (\1)"),
        (
            r"no usable text in response · check API protocol",
            "",
            "в ответе нет текста, проверьте протокол профиля",
        ),
        (r"check model, protocol and input size", "", "проверьте модель, протокол и объём"),
        (r"check API key", "", "проверьте ключ"),
        (r"check model access", "", "проверьте доступ к модели"),
        (r"check model and endpoint", "", "проверьте модель и адрес"),
        (r"request timed out", "", "время ожидания вышло"),
        (r"reduce the context", "", "уменьшите объём материалов"),
        (r"rate limit or quota reached", "", "исчерпан лимит запросов или квота"),
        (r"provider unavailable", "", "сервис недоступен"),
        (r"check provider settings", "", "проверьте настройки сервиса"),
        (r"retry after (\d+) s", "", r"повторить через \1 с"),
    )
)

# The full-screen terminal has commands and launch flags where the desktop has buttons.
# These run first, so RULES translates only what they leave in English.
TERMINAL = tuple(
    (re.compile(pattern), ru)
    for pattern, ru in (
        # Desktop wording that would point to a missing control or lose a useful hint
        (
            r"PDF has (\d+) pages\. Select up to (\d+) with --pages (1-\d+)",
            r"В PDF страниц: \1. Запустите eye с --pages \3, не больше \2 за раз",
        ),
        (
            r"Too much PDF text\. Choose fewer pages with --pages",
            "В PDF слишком много текста. Запустите eye с --pages и выберите меньше страниц",
        ),
        (
            r"No PDF text found\. Scanned pages need OCR first",
            "В PDF нет текста. Для скана запустите eye с --ocr rus",
        ),
        (
            r"Almost no text found\. The page may need JavaScript\. Try --render",
            "Текста почти нет. Возможно, нужен JavaScript: запустите eye с --render",
        ),
        (
            r"OCR reads up to 10 pages\. Choose a range with --pages",
            "За раз распознаётся до 10 страниц. Укажите диапазон в --pages",
        ),
        (
            r"Set BRAVE_SEARCH_API_KEY or choose --source auto",
            "Задайте BRAVE_SEARCH_API_KEY или введите /source auto",
        ),
        (
            r"Incomplete comparison\. Use /full or increase the budget\.",
            "Часть изменений скрыта. Введите /full или увеличьте бюджет.",
        ),
        (
            r"The snapshot has changed\. Review again before saving",
            "Снимок уже изменился. Введите /changes ещё раз",
        ),
        (
            r"Open one direct URL or local file to compare versions",
            "Для сравнения откройте одну ссылку или один файл",
        ),
        (
            r"Cannot store baseline\. Check EYE_STATE_DIR",
            "Нет доступа к папке снимков. Проверьте EYE_STATE_DIR",
        ),
        (
            r"To search the whole web, turn on Keenable: eye --keenable on",
            "Чтобы искать по всему интернету, введите /keenable",
        ),
        (r"Use /keenable on or /keenable off", "Введите /keenable on или /keenable off"),
        (r"Unknown agent\. Try eye --agents", "Нет такого профиля. Список открывает F6"),
        (r"Choose a source from (.+)", r"Выберите источник поиска: \1"),
        (r"Choose a source", "Укажите файлы или ссылки после /batch"),
        # Errors and notes that the desktop never shows
        (r"\bsource (\d+): ", r"источник \1: "),
        (
            r"For a local document use eye --file PATH",
            "Чтобы открыть документ, введите /file ПУТЬ",
        ),
        (
            r"Pass up to 5 URLs or shortcuts\. Use --focus for terms",
            "Введите до 5 ссылок без других слов. Тему задаёт /focus",
        ),
        (
            r"--pages needs a PDF URL, --file or stdin",
            "Для --pages нужна ссылка на PDF или файл в --file",
        ),
        (
            r"Clipboard unavailable\. Try /save or redirect the output",
            "Буфер обмена недоступен. Введите /save",
        ),
        (r"Run a search before choosing a result", "Сначала найдите что-нибудь"),
        (r"Choose up to five numbers from 1 to (\d+)", r"Выберите до пяти номеров от 1 до \1"),
        (
            r"Use /links to browse this page or /back for results",
            "Введите /links для ссылок на странице или /back для результатов",
        ),
        (r"Nothing to save yet", "Сохранять пока нечего"),
        (r"Use /save notes\.txt or /save notes\.md", "Введите /save notes.txt или /save notes.md"),
        (r"File exists\. Choose a new name", "Такой файл уже есть. Выберите другое имя"),
        (r"Could not save file \((\w+)\)", r"Не удалось сохранить файл (\1)"),
        (r"Read a page or file first", "Сначала откройте страницу или файл"),
        (r"Read a page first", "Сначала откройте страницу"),
        (
            r"Use /changes before /accept or /context",
            "Перед /accept и /context введите /changes",
        ),
        (r"No previous view", "Назад идти некуда"),
        (r"No next view", "Вперёд идти некуда"),
        (r"Use /budget 300 or /budget auto", "Введите /budget 300 или /budget auto"),
        (r"Unknown command\. Type /help", "Нет такой команды. Введите /help"),
    )
)


KEENABLE = "https://keenable.ai/terms"


def keenable_scope(ru):
    """Who follows the choice. The desktop says this in its own words."""
    if ru:
        return "Выбор действует для окна, терминала и подключённых к eye программ с ИИ."
    return "The choice covers the window, the terminal and AI programs connected to eye."


def about_keenable(ru):
    """What a person agrees to. The desktop, the terminal and the command line show the same."""
    if ru:
        return [
            "eye сначала ищет в DuckDuckGo. Если он ничего не нашёл, недоступен или не ответил за "
            "секунду, eye может спросить Keenable. Этот сервис ищет по всему интернету бесплатно и "
            "без регистрации.",
            "Keenable получает текст запроса и ваш IP-адрес. Сервис хранит их, срок не называет и "
            "может улучшать и обучать на них свои продукты. Страницы, которые вы открываете, и ваши "
            "файлы туда не отправляются.",
            f"Включая поиск, вы соглашаетесь с условиями сервиса: {KEENABLE}",
        ]
    return [
        "eye asks DuckDuckGo first. When it finds nothing, is unavailable or takes longer than a "
        "second, eye can ask Keenable. This service searches the whole web, free and without an "
        "account.",
        "Keenable receives the words of your search and your IP address. It keeps them, does not "
        "say for how long, and may use them to improve and train its products. The pages you open "
        "and your files are not sent there.",
        f"By turning it on you accept the terms of the service: {KEENABLE}",
    ]


def explain(text, ru):
    for pattern, en, translated in RULES:
        replacement = translated if ru else en
        if replacement:
            text = pattern.sub(replacement, text)
    return text


def explain_terminal(text):
    """Russian for the full-screen terminal. English there stays exactly as raised."""
    for pattern, translated in TERMINAL:
        text = pattern.sub(translated, text)
    return explain(text, True)
