# worker — generator on the RTX 3080 PC (Windows)

Takes tasks from RabbitMQ one at a time, generates via the ComfyUI API, checks the image with an
NSFW classifier, uploads it to S3 via a one-time URL and reports the result to the bot.
No ports are opened on the PC, no database access, no S3 keys.

## Setup

1. Python 3.11+ (python.org, tick "Add to PATH").
2. The server must be reachable: `http://<server-IP>:15672` opens the RabbitMQ UI.
3. ComfyUI Desktop is running and `http://127.0.0.1:8000/system_stats` opens.
   If the port differs, check ComfyUI settings (Server Config) and fix `COMFY_URL`.
4. Run `install.bat`, then open `.env` and set `AMQP_URL` (worker password from `infra/.env`).
5. Run `run.bat`. The log should show `connected to RabbitMQ` and `accepting tasks`.

The first start downloads the NSFW model (~350 MB) into the HuggingFace cache.

## Workflow

`workflow/qwen_image_api.json` is your ComfyUI export (File -> Export (API)).
The worker fills a copy of it:

| Node | What is filled in |
|------|-------------------|
| 67 CLIPTextEncode | prompt |
| 71 CLIPTextEncode | negative prompt (if the bot sends one) |
| 70 KSampler | seed (random), steps/cfg (if set on the bot side) |
| 68 EmptySD3LatentImage | width/height |
| 75 SaveImage | replaced with PreviewImage so files do not pile up |

Changed the workflow in ComfyUI? Export it again, put it here, check the node IDs in `.env`.

## Pause (e.g. to play games)

- `pause.bat`: stops taking new tasks, finishes the current one; the bot says "generator paused".
- `resume.bat`: takes tasks again.

If ComfyUI is closed, the worker stops taking tasks by itself and resumes when ComfyUI is back.

## Reliability

- `prefetch=1`, manual ack: a task is acknowledged only after the image is uploaded.
- Worker or PC crashed: RabbitMQ puts the task back into the queue.
- A task longer than `TASK_TIMEOUT_SEC` is interrupted (`/interrupt`) and requeued.
- After 3 failed deliveries the task goes to `gen.tasks.dlq` and the bot reports an error to the user.

## Autostart with NSSM

```bat
nssm install TgImageWorker "C:\Users\victor\private\tg-image-bot\worker\.venv\Scripts\python.exe" "-m app.main"
nssm set TgImageWorker AppDirectory "C:\Users\victor\private\tg-image-bot\worker"
nssm set TgImageWorker AppStdout "C:\Users\victor\private\tg-image-bot\worker\worker.log"
nssm set TgImageWorker AppStderr "C:\Users\victor\private\tg-image-bot\worker\worker.log"
nssm set TgImageWorker AppExit Default Restart
nssm start TgImageWorker
```

ComfyUI Desktop must also start at login. Disable sleep mode, or everything goes to sleep at night.
