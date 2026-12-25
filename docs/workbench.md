# Using agents in eye

[На русском](#настройка) · [Configure an external MCP client to call eye](agents.md)

## Start locally

Run `eye` in a terminal. Press `F1` or type `/` to filter commands in English or Russian. Press `F8` to switch languages. Set `EYE_LANG=ru` or use `eye --lang en` for a specific language at launch. `--plain`, `NO_COLOR` and `TERM=dumb` select the simpler reader.

Try this with the bundled article, one line at a time. First use of the tokenizer downloads a vocabulary.

```text
/demo
/pin
/note Keep the guide short for a traveler without mobile data.
/handoff How do I check and update my offline maps?
```

![Agent handoff with two local items](handoff.png)

Press `Ctrl+Y` to copy the report or type `/save prompt.md` to write a new file. The clipboard may need a clipboard utility on Linux. `/handoff` works without an AI provider. `Ctrl+D` or `/pin` adds the entire current report, including its citations. In a result list, press Space to mark pages and Enter to open them before pinning the selection. `F4` or `/desk` shows the desk. `/drop 2` removes item two, `/undo` removes the last item. Up to 20 items and 200,000 characters fit on the desk.

## Connect a profile

Run `eye --agents` to see profile settings. This checks for model and key configuration locally. It does not test network access, permissions or model availability. Use `F6` or `/agent NAME` to pick a profile, `/model ID` to change the model for this session. For a persistent default, set `EYE_AGENT` and the corresponding environment variable below before starting eye.

| Profile | Model setting | Key variable | Protocol |
| --- | --- | --- | --- |
| `openai` (default) | `OPENAI_MODEL` (default `gpt-5-mini`) | `OPENAI_API_KEY` | [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/) |
| `claude` | `ANTHROPIC_MODEL` | `ANTHROPIC_API_KEY` | [Messages](https://platform.claude.com/docs/en/api/messages/create) |
| `ollama` | `OLLAMA_MODEL` | none | Chat Completions on 127.0.0.1 port 11434 |
| `lmstudio` | `LMSTUDIO_MODEL` | none | Chat Completions on 127.0.0.1 port 1234 |

For local use, start your server and load a model first. For example, with `llama3.2` available in Ollama, enter the following in eye.

```text
/agent ollama
/model llama3.2
/chat
Suggest three names for a reading group.
```

**Review before sending.** Scroll with PgDn. Check the destination, model, instructions, history and context. Press `Ctrl+G` to send or Esc to cancel. While waiting for a reply, Esc only stops waiting. Requests already sent may still run and incur costs. No response is executed as a command.

| Action | What eye sends after confirmation |
| --- | --- |
| `F7` or `/ask QUESTION` | Question plus desk contents. If the desk is empty, the current report is used when available |
| `/brief`, `/compare`, `/tasks` | Summary, comparison or checklist instruction plus the same material |
| `/chat` | Toggles chat mode. Each ordinary line sends the message, pinned items and the last three question and answer pairs for that profile and model. The current page is excluded unless pinned |
| `/reset` | Clears the current model's chat context locally. Prior screens can still be viewed with `/back` |

A nonempty desk takes precedence even after you open a new page. The indicator ◆ counts items. Check `F4` before sending. Keep important material with `/save` before quitting. The desk, model overrides, last five prior views and conversations stay in memory only. Files saved manually and `--changes` snapshots persist. Check your provider’s retention and billing settings separately.

### Custom profiles

Copy [the sample](../examples/agents.json) to `~/.config/eye/agents.json` or specify the path with `EYE_AGENTS_FILE`. Replace the example URL and model before use. Restart eye after editing. A profile needs a unique name, complete `url` and `model`. Optional fields are `instructions`, `protocol` (`chat` or `messages`) and `key_env`. Only use endpoints you trust. Use HTTPS for remote hosts. HTTP is allowed for `localhost`, `127.0.0.1` and `::1`. Credentials, query parameters and fragments in URLs are rejected. Custom key variable names must match `EYE_[A-Z0-9_]+_KEY`. Store the key in the environment, never in the JSON file or the prompt.

### Scripts

**`--ask` sends immediately**, including any supplied file, pipe or web excerpt. Before sending, eye reports source failures and the number of sources omitted to fit the budget on stderr. The JSON answer keeps the same fields. The following example makes a request to a running local server.

```sh
eye --agent ollama --model llama3.2 --demo --ask "When does the map expire?" --json
```

The JSON answer contains `agent`, `model` and `text`. `--budget` limits the source excerpt only. `--stats` measures extraction, not API billing. The preview counts text with `cl100k_base`. The provider's own tokenizer, message formatting, reasoning and output can change the billed total. eye uses one text request without tool calls, automatic retries or redirects. The Messages adapter requests up to 2,048 output tokens. Request and response bodies are each limited to 4 MiB.

## Настройка

Запустите `eye --lang ru`. Клавиша `F1` показывает команды, `F6` открывает выбор профиля, `F8` меняет язык. Построчный режим `--plain` предназначен для чтения. Для стола и чата запустите обычный `eye` в терминале с поддержкой цвета.

**Сначала можно попробовать без API.** Введите по очереди `/demo`, `/pin`, `/note Ответ для путешественника` и `/handoff Как обновить карты?`. Скопируйте текст через `Ctrl+Y` или сохраните командой `/save prompt.md`. Новый файл не перезаписывает существующий.

![Локальное задание со статьёй и заметкой](handoff-ru.png)

**Для подключения модели** выполните `eye --agents` в оболочке. Это проверка настроек без сетевого запроса. Для OpenAI задайте переменную `OPENAI_API_KEY` и при необходимости `OPENAI_MODEL`. Для Claude нужны `ANTHROPIC_API_KEY` и `ANTHROPIC_MODEL`. Значения ключей задавайте в окружении до запуска eye. Профиль по умолчанию выбирает `EYE_AGENT`.

Для локальной модели сначала запустите Ollama или сервер LM Studio и загрузите нужную модель. Пример для Ollama с установленной моделью `llama3.2` внутри eye.

```text
/agent ollama
/model llama3.2
/chat
Предложи три названия книжного клуба.
```

Для собственного сервера скопируйте [пример](../examples/agents.json) в `%USERPROFILE%\.config\eye\agents.json` на Windows или `~/.config/eye/agents.json` на macOS и Linux. Другой путь задаёт `EYE_AGENTS_FILE`. Укажите полный адрес метода, модель и при необходимости имя переменной вида `EYE_REVIEWER_KEY`. Для формата Chat Completions укажите `chat`, для Messages укажите `messages`. Удалённые серверы требуют HTTPS. Изменения файла применяются при следующем запуске.

- `F4` показывает стол. `/pin` закрепляет всю текущую выжимку. Для выбора нескольких статей отметьте их пробелом и нажмите Enter перед закреплением. `/drop 2` убирает второй материал, `/undo` убирает последний. На столе помещается до 20 материалов общим объёмом до 200 000 символов.
- `/ask вопрос`, `/brief`, `/compare` и `/tasks` передают содержимое стола, а при пустом столе используют текущую выжимку. Проверьте материалы после открытия другой статьи.
- `/chat` включает и выключает диалог. Из контекста уходят только закреплённые материалы и последние три пары вопрос–ответ для выбранных профиля и модели. `/reset` очищает этот контекст диалога. Предыдущие экраны могут остаться в истории навигации.
- Проверьте адрес и весь текст через PgDn. `Ctrl+G` отправляет запрос. Esc отменяет предпросмотр. После отправки Esc только прекращает ожидание ответа. У внешних сервисов возможны расходы.
- Для скриптов `eye --agent ollama --model llama3.2 --demo --ask "Когда обновлять карту?" --json` отправляет запрос **сразу, без подтверждения**. Входной файл или текст из конвейера тоже попадёт в запрос. Перед отправкой eye сообщает в stderr об ошибках чтения и количестве источников, которые не поместились в лимит. Лимит `--budget` относится к выжимке. Стоимость у провайдера зависит также от модели, истории, инструкций и ответа.

Перед выходом сохраните нужный текст через `/save`. Стол и диалоги хранятся в памяти сеанса. Правила хранения данных у внешних провайдеров могут отличаться.
