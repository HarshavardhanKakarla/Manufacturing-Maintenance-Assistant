# Manufacturing Maintenance Assistant

A RAG model that answers questions from equipment manuals and maintenance notes. It retrieves passages using OpenAI embeddings, generates an answer constrained to those passages, and displays the passages with source references. A fictional conveyor manual is included so the app has sample content immediately.

This is an information-support demo, not a maintenance procedure or a substitute for qualified personnel. Do not use it to operate real equipment.

## Architecture

```mermaid
flowchart TD
    U[Technician] -->|Upload manuals and ask a question| W[Flask web app]
    M[Sample manual] --> X[Extract text from PDF, TXT, or Markdown]
    W --> X
    X --> C[Split text into overlapping chunks]
    C -->|Passages| E[OpenAI embeddings]
    E --> V[(SQLite passage and vector store)]

    U -->|Question| W
    W --> QE[Embed question]
    QE --> R[Cosine-similarity retrieval]
    V --> R
    R -->|Top matching passages| G[Grounded answer generation]
    G -->|Question and passages| L[OpenAI chat model]
    L -->|Answer with source labels| W
    R -->|Source passages and references| W
```

The app uses a single retrieval-and-generation workflow; it does not run
multiple autonomous agents. Retrieved passages are shown with the answer so
users can inspect its source. Indexed documents are shared with signed-in users
in the organization.

## App preview

![Manufacturing Maintenance Assistant web interface](https://raw.githubusercontent.com/HarshavardhanKakarla/Manufacturing-Maintenance-Assistant/60c307305888288b90f2545ed0d7da9bfaa22c2e/docs/screenshots/maintenance-assistant.png)

The preview is loaded from an immutable GitHub commit URL. Its image file will
be removed from the current branch after publishing, but will remain available
in Git history for this README.

## Run locally

1. Use Python 3.10 or newer. From the project directory, create and activate the virtual environment named `llm`, then install the pinned dependencies:

   ```powershell
   python -m venv llm
   .\llm\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Create your local `.env` from the example:

   ```powershell
   Copy-Item .env.example .env
   ```

   Edit `.env` and replace `your_openai_api_key_here` with your OpenAI API key.
   The app loads `.env` from the project directory. It is ignored by Git; never
   commit real credentials. Model names and Flask options can also be configured
   there. The development configuration permits local access; production must
   use App Service authentication and an allowed email domain.

3. Start the app from the project directory:

   ```powershell
   .\run.bat
   ```

4. Open `http://127.0.0.1:5000`, choose **Index documents**, then ask a question.
   You can optionally add PDF, TXT, or Markdown documents. The app extracts
   text locally and sends text passages to OpenAI for embeddings and answer
   generation.

The SQLite index persists across application restarts. Scanned PDFs require OCR
before they can be searched.

Optional environment settings:

- `OPENAI_CHAT_MODEL` (default: `gpt-4.1-mini`)
- `OPENAI_EMBEDDING_MODEL` (default: `text-embedding-3-small`)

## Run tests

```powershell
python -m unittest discover -s tests
```

The tests cover document extraction, chunking, cosine similarity, and retrieval
filtering. Model quality and citation faithfulness should also be evaluated
with a larger set of real test questions before using the pattern in production.

## Azure App Service deployment

`infra/main.bicep` provisions a Linux Azure App Service with HTTPS-only access,
Google sign-in for any Google account, a health check, and a Gunicorn startup
command. Any authenticated user can ask questions against the shared knowledge
base; only explicitly configured document admins can replace it. Set up a
Google OAuth client first and register this callback:

```text
https://<app-name>.azurewebsites.net/.auth/login/google/callback
```

Deploy to an existing resource group with Azure CLI. Supply `googleClientSecret`,
`openAiApiKey`, and `flaskSecretKey` through your approved secret manager or
deployment pipeline; do not commit them to a parameter file or shell script.
Generate a unique Flask key with `python -c "import secrets; print(secrets.token_urlsafe(64))"`.

The deployment uses a single App Service instance and SQLite on App Service
persistent storage. All signed-in users share the same index, so only upload
documents intended for everyone who can sign in. This is not a horizontally
scalable database setup. Configure and test
backups for `/home/data/assistant.sqlite3`; migrate to a managed database and
object storage before scaling out or handling high availability requirements.
Before real-world use, also establish operational monitoring, backup/restore
procedures, retention rules, and a reviewed set of evaluation questions.

Google sign-in is enforced by Azure App Service Authentication, without an
email-domain restriction. Set `APP_ENV=production` and
`APP_SERVICE_AUTH_ENABLED=true` only when App Service Authentication is enabled
and configured. `TRUSTED_HOSTS` must contain the App Service hostname (and any
custom domains). Set `DOCUMENT_ADMIN_EMAILS` to a comma-separated allowlist of
individual email addresses; only those users can replace the shared document
index. Production startup intentionally fails closed if authentication, trusted
hosts, an admin allowlist, or the OpenAI and Flask secrets are missing.
