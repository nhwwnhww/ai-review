# AiReview: An Open Platform for Accelerating Systematic Reviews with LLMs


<p align="center">
| <a href="https://ielab.io/projects/systematic-reviews.html"><b>Project page</b></a> |
 <a href="https://arxiv.org/abs/2502.03400"><b>Demo Paper</b></a>  | <a href="https://aireview.ielab.io/"><b>Website</b></a> |
<a href="https://github.com/ielab/densereviewer"><b>Dense Reviewer</b></a>
</p>


<p align="center">
  <img src="assets/introduction.svg" style="width: 100%; height: auto;">
</p>

AiReview is a flexible, open platform for accelerating systematic reviews with large language models (LLMs). It enables researchers and librarians to LLM-assisted titles and abstract screening with three defined roles and seven pipelines composed of the roles, offering transparent, configurable, and interactive support for evidence-based screening tasks.

## Features
<p align="center">
  <img src="assets/roles.svg" style="width: 90%; height: auto;">
</p>


- **Flexible LLM Integration**: Transpartent control over LLMs used, from configurations to prompts.
- **Three LLM Roles Framework**: 
  - **Pre-reviewer**: Scores studies before human review, aiding initial prioritization
  - **Co-reviewer**: Real-time assistance during human screening with SR Assistant
  - **Post-reviewer**: Quality control and decision validation after screening
- **Configurable Interaction Levels**: Choose between low-support (on-demand) and high-support (always visible) LLM assistance for bias control
- **Multiple Pipeline Modes**: Seven different LLM usage patterns from single-role (e.g. Pre-Only) to full assistance workflows


## Installation

#### Prerequisites:
 [Docker](https://docs.docker.com/get-started/get-docker/) and [Docker Compose](https://docs.docker.com/compose/)


### 1. Get the Code

```bash
git clone https://github.com/ielab/ai-review.git

cd ai-review
```


### 2. Launch AiReview
```bash
docker-compose build backend --no-cache --build-arg BUILD_OS=$(uname -s)

# start the app
docker compose up -d
```


### Local Ollama model (Windows + Docker Desktop)

The existing public site at `https://nhwwnhww.xyz/aireview/` needs a separate
subpath build. `npm.cmd run build` now builds both the localhost root and
`dist/aireview`, so rebuilding the default output does not leave the public
subpath missing. To rebuild only the public subpath while preserving the root
output, run `npm.cmd run build:aireview` from `frontend`. This sets the API path
to `/aireview/api` and sends chat WebSockets directly to the existing
`https://api.nhwwnhww.xyz/aireview/api` origin. No dependency installation or
Nginx change is required. Verify both URLs after building.

The existing Windows task `AiReview Plink Tunnel` runs the supervisor from
`C:\Users\nhwen\AppData\Local\AiReview-SSH`. Its source is kept in
`scripts/Start-AiReviewTunnel.ps1` with `scripts/Check-Tunnel.sh`. In addition
to remote loopback checks, the supervisor checks the HTTPS origin every
20 seconds (8-second request timeout) and restarts only its own Plink child
after three consecutive failures. Events are written to `tunnel-watchdog.log`
beside the installed script. A running task or TCP connection alone does not
prove forwarding works; verify the public login page and API response.
The previous installed supervisor is backed up as
`Start-AiReviewTunnel.ps1.pre-windows-watchdog` in that directory. To roll back,
stop the dedicated task, restore that file as `Start-AiReviewTunnel.ps1`, then
start the same task and verify the public URL. This does not change the VPS
vhost, forwarding destination, authentication, or any review data. Public
availability still requires this Windows host, Docker, and its network to be up.

Screening and chat support the locally installed `qwen2.5:7b-instruct` and
`qwen2.5:3b-instruct`, and `qwen3.5:9b` models
through Ollama's [OpenAI-compatible API](https://docs.ollama.com/api/openai-compatibility).
Keep Ollama running on Windows. No new Python dependencies are required.
This checkout also includes the missing `chat` initial migration, which creates
the `chat_session` table needed by the existing chat feature. Backend startup
applies it automatically, or run `docker compose exec -w /app/backend/src backend
python manage.py migrate chat` once. It does not rewrite existing review data.

The backend defaults to the following settings; override them in
`backend/src/.env` if needed:

```dotenv
OLLAMA_BASE_URL=http://host.docker.internal:11434/v1
OLLAMA_MODEL=qwen3.5:9b
```

For a backend running directly on the host instead of Docker, use
`http://localhost:11434/v1`. The configured local model uses a placeholder API key
internally; OpenAI credentials are only needed when selecting a cloud model.
GPT-4o remains available and uses the original OpenAI provider.

To add the 3B model on another machine, run `ollama pull qwen2.5:3b-instruct`
on the Ollama host (approximately 1.9 GB). Select **Qwen 2.5 3B Instruct
(Ollama)** when creating a review or in an existing review's model settings,
then apply the change. All local models share `OLLAMA_BASE_URL`; the default
is Qwen 3.5 9B. The backend also recognizes `qwen2.5:3b` if that exact tag is
installed in Ollama; model tags are passed through without renaming.
No database migration or additional dependencies are needed for 3B support.
To roll back, select 7B and apply the change. An already-open chat keeps its
model until the WebSocket reconnects; reopen chat after switching models.

For Qwen 3.5 9B, install the official tag with `ollama pull qwen3.5:9b` if
needed, then select **Qwen 3.5 9B (Ollama)** and apply the change. This uses
the official tag, not the separate `batiai/qwen3.5-9b:latest` community model.
Screening and chat request final answers with `reasoning_effort="none"` so
the existing text interface does not consume a separate thinking stream.
See [Ollama thinking controls](https://docs.ollama.com/api/openai-compatibility).
The new-review default is Qwen 3.5 9B. No additional dependencies or migrations are
required; select an existing model to switch back. Use a new review when
comparing models because existing cached results may be reused.

For local development in PowerShell:

```powershell
# From the project root; the backend image must already exist.
docker compose up -d postgres_db redis backend celery_worker
# Reload backend Python code after updating this checkout.
docker compose restart backend

# In a second terminal:
cd frontend
# First-time setup only; do not overwrite an existing .env.local.
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm.cmd ci
npm.cmd run dev
```

If changing container environment variables, recreate the affected service with
`docker compose up -d --force-recreate backend` rather than only restarting it.

New review configurations default to **Qwen 3.5 9B (Ollama)**. For an
existing review, select that model under **Large Language Model** and apply the
change. Existing stored GPT-4o configurations and cached results are preserved;
cached results are not regenerated when switching models. Use a new review for
an unambiguous local-model trial.

The Vite development proxy forwards both API and WebSocket traffic to the local
backend. Restart Vite after updating its configuration. For deployment through
Nginx, configure the corresponding `/api` and WebSocket proxy routes yourself.

The displayed local-model API cost is zero (excluding electricity/hardware).
Token counts remain estimates, not measurements from Qwen's tokenizer. Local
model screening quality, context limits, and speed should be evaluated on your
own documents before batch use. To switch back to the cloud, select GPT-4o and
provide a valid `OPENAI_API_KEY`.

Screening tasks are sent as user requests (the prompt JSON's historical
`assistant` key is preserved). Empty model outputs are reported as errors and
are not cached; previously cached blank responses are regenerated on request.
Existing nonblank results and human decisions are preserved.

In the screening interface:

- **PICO Extraction** works when the Co role is enabled.
- **Ask AI** and free-form chat require **High Support**. **Request AI Suggestion**
  only reveals an existing pre-review result.
- **Detailed Reasoning** requires a prior Co rating: enable High Support and run
  **Ask AI** for the same study first. Low Support intentionally disables the
  free-form chat input.

Keep the chat table when reverting the LLM configuration; reversing the chat
migration would delete any saved chat history. The unrelated existing `review`
model/migration mismatch is not changed by this integration.

Regression checks (no model inference or database writes):

```powershell
docker compose exec -T -w /app/backend/src backend python manage.py test ai_review.test_llm --noinput
cd frontend
npm.cmd run build
```

## System Architecture

AiReview consists of two Docker containers: 

1. **Frontend**: Vue.js-based web interface with Tailwind CSS styling, served via Nginx. 
2.
2. **Backend**: Python-based back end with REST and WebSocket APIs (Django), PostgreSQL database, RabbitMQ message queuing, and Celery task manager for for LLM-assisted screening.

## License

This project is licensed under the GNU Affero General Public License v3.0 (AGPL-3.0) with additional clauses - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

We extend our gratitude to the engineering team of AI DETA Technologies Co. for their consultation and support in developing DenseReviewer.


## Citation

If you find this repo useful for your research, please kindly cite the following paper:

```bibtex
@inproceedings{2025maoaireview,
  author       = {Xinyu Mao and Teerapong Leelanupab and Martin Potthast and Harrisen Scells and Guido Zuccon},
  title        = {AiReview: An Open Platform for Accelerating Systematic Reviews with LLMs},
  booktitle    = {Proceedings of the 48th International ACM SIGIR Conference on Research and Development in Information Retrieval},
  series       = {SIGIR '25},
  year         = {2025},
  publisher    = {ACM},
  doi          = {10.1145/3726302.3730133}
}
```

## Contact

For questions and feedback, please open an issue on GitHub or contact the authors directly.
