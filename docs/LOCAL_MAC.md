# Run AiReview on your Mac

Install and open Docker Desktop. The startup script also needs the Mac's `python3` command. This setup runs natively on Apple Silicon and uses a separate local database.

From the repository folder:

```bash
bash scripts/local.sh up
bash scripts/local.sh credentials
```

Open [AiReview](http://localhost:4173). Log in with the generated `localdemo` credentials. Open **My Dataset/Review** and start **Local demo - synthetic studies**. It contains four fictional studies across two pages. You can include and exclude studies, change decisions, reload, finish, and inspect the summary.

The first start downloads container images and builds the backend. Later starts reuse those images. The script preserves your generated settings, database, uploaded files, demo password, and review decisions.

## Stop, restart, and inspect

```bash
bash scripts/local.sh down
bash scripts/local.sh up
bash scripts/local.sh status
bash scripts/local.sh logs backend
```

`down` stops this local stack and retains its database. The deployment's `docker-compose.yml` is separate. The local stack publishes only `127.0.0.1:4173` and `127.0.0.1:8000`; Postgres and Redis stay inside its Docker network.

Settings are generated in the ignored, private `backend/src/.env.local`. Change settings there, then rerun `up`. Uploaded files live under the ignored `user-corpus/` folder. The database uses the `aireview-local` Compose project's `postgres_data` volume.

After editing frontend code, rerun `up` to rebuild its image. After editing backend Python code, reload the running processes with:

```bash
docker compose -f docker-compose.local.yml restart backend worker
```

## Local AI assistance

Start Ollama on your Mac. The default model is `qwen3.5:4b`. If that model is not installed, download it with:

```bash
ollama pull qwen3.5:4b
```

The backend reaches Ollama at `http://host.docker.internal:11434/v1`. Ordinary screening decisions work without Ollama. AI suggestions and chat need the service and selected model to be available. The demo uses on-demand co-reviewer assistance and makes no automatic cloud requests. No OpenAI API key is required for the local model.

Use the right-hand arrow on the screening page to open **SR Assistant**. Choose **PICO Extraction** or **Detailed Reasoning** to request assistance. Set **AI Interaction** to **High** to enable the free-text chat input.

The local backend image exports the main dependencies from the existing Poetry lock. It omits unused legacy FAISS and Linux-only dense-retrieval packages so it can build on Apple Silicon. Dense ranking is already unimplemented in the application; this setup does not add it.

## Sign-up and one-time passwords

Local development prints OTP codes in the backend logs instead of sending email:

```bash
bash scripts/local.sh logs backend
```

Look for `Local development OTP`. This behavior is enabled only by the local settings and requires `DEBUG=True`. It does not configure real email delivery. Use the generated demo login to start without signing up.

## Verify changes

```bash
docker compose -f docker-compose.local.yml exec -T backend \
  python manage.py test review.tests ai_review.test_llm ai_review.test_local chat.test_websocket_access --noinput
python3 .cursor/skills/verify-inclusion-lists/check_inclusion.py
docker compose -f docker-compose.local.yml exec -T frontend npm run build
```

The browser verification helper can check the running stack without launching another frontend:

```bash
bash .cursor/skills/verify-aireview/scripts/verify.sh doctor
bash .cursor/skills/verify-aireview/scripts/verify.sh drive login
```

The login helper opens and dismisses dialogs; it does not log into the backend. An authenticated pilot check must also cover both review pages, decision persistence, completion, and summary counts. This local setup uses synthetic data and does not establish readiness for a participant study.
