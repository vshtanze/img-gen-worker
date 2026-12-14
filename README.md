# worker — генератор на ПК с RTX 3080 (Windows)

Берёт задачи из RabbitMQ по одной, генерирует через API ComfyUI, проверяет картинку
NSFW-классификатором, загружает её в S3 по одноразовой ссылке и сообщает боту результат.
Порты на ПК не открываются, к базе доступа нет, S3-ключей нет.

## Установка

1. Python 3.11+ (python.org, галочка «Add to PATH»).
2. VPN до сервера (Tailscale) — проверь, что открывается `http://<VPN-IP>:15672`.
3. ComfyUI Desktop запущен; `http://127.0.0.1:8000/system_stats` открывается.
   Если порт другой — посмотри в настройках ComfyUI (Server Config) и поправь `COMFY_URL`.
4. `install.bat` → открой `.env`, впиши `AMQP_URL` (пароль worker из `infra/.env`).
5. `run.bat`. В логе должно быть `connected to RabbitMQ` и `accepting tasks`.

Первый запуск скачивает NSFW-модель (~350 МБ) в кэш HuggingFace.

## Workflow

`workflow/qwen_image_api.json` — твой экспорт из ComfyUI (File → Export (API)).
Воркер подставляет в копию:

| Узел | Что подставляется |
|------|-------------------|
| 67 CLIPTextEncode | промпт |
| 71 CLIPTextEncode | negative (если бот прислал) |
| 70 KSampler | seed (случайный), steps/cfg (если заданы в боте) |
| 68 EmptySD3LatentImage | width/height |
| 75 SaveImage | заменяется на PreviewImage, чтобы не копить файлы |

Поменял workflow в ComfyUI → экспортируй заново, положи сюда, проверь номера узлов в `.env`.

## Пауза (например, чтобы поиграть)

- `pause.bat` — перестаёт брать новые задачи, текущую доделывает, бот пишет «генератор на паузе».
- `resume.bat` — снова принимает задачи.

Если ComfyUI закрыт, воркер сам перестаёт брать задачи и возвращается, когда ComfyUI поднимется.

## Надёжность

- `prefetch=1`, ручной ack: задача подтверждается только после загрузки картинки.
- Упал воркер или ПК — RabbitMQ вернёт задачу в очередь.
- Задача дольше `TASK_TIMEOUT_SEC` прерывается (`/interrupt`) и возвращается в очередь.
- После 3 неудачных доставок задача уходит в `gen.tasks.dlq`, бот сообщает юзеру об ошибке.

## Автозапуск через NSSM

```bat
nssm install TgImageWorker "C:\Users\victor\private\tg-image-bot\worker\.venv\Scripts\python.exe" "-m app.main"
nssm set TgImageWorker AppDirectory "C:\Users\victor\private\tg-image-bot\worker"
nssm set TgImageWorker AppStdout "C:\Users\victor\private\tg-image-bot\worker\worker.log"
nssm set TgImageWorker AppStderr "C:\Users\victor\private\tg-image-bot\worker\worker.log"
nssm set TgImageWorker AppExit Default Restart
nssm start TgImageWorker
```

ComfyUI Desktop тоже должен стартовать при входе в систему. И отключи спящий режим, иначе ночью всё уснёт.
