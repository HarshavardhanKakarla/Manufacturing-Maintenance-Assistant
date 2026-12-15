# Workwise AI

Workwise AI is a reusable document question-answering starter for organizations.
It retrieves relevant passages from an indexed knowledge base, drafts answers
grounded in those passages, and displays source references so users can verify
the response.

The repository includes a clearly labeled synthetic demo pack covering IT
support, new-starter FAQs, customer support, and how to use Workwise AI. The
fictional examples let users try questions and citations before replacing or
augmenting the content with documents their organization has approved.

## Architecture

```mermaid
flowchart TD
    U[User] -->|Ask a question| W[Flask web app]
    M[Synthetic demo documents or organization files] --> X[Extract text from PDF, TXT, or Markdown]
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
multiple autonomous agents. Indexed content is shared with all users of that
deployment. This is a starter to adapt and deploy for an organization, not a
multi-tenant service: separate organizations need separate deployments and
isolated data stores.

## Synthetic demo pack

The files in `data/demo/` are fictional examples for trying the app:

- `workwise-ai-guide.md` explains the demo and how to use source citations.
- `northstar-it-support.md` contains sample IT support targets and account
  safety guidance.
- `northstar-new-starter-faq.md` shows onboarding and access-request content.
- `northstar-customer-support.md` demonstrates customer issue triage.

Every file is labeled as synthetic; none represents real employment terms,
customer commitments, security procedures, or company policy. Ask questions
such as “How should a new starter request application access?” and inspect the
retrieved passages. Do not treat generated answers or the examples as official
policy.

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
   use App Service authentication and configured document administrators.

3. Start the app from the project directory:

   ```powershell
   .\run.bat
   ```

4. Open `http://127.0.0.1:5000`, choose **Build shared knowledge base**, keep
   **Include synthetic demo documents** checked, then ask a question. To try
   your organization's content, upload authorized PDF, TXT, or Markdown
   documents. Uncheck the sample pack to index only the uploaded files.
   Document text is extracted locally; text passages are sent to OpenAI for
   embeddings and answer generation.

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
documents intended for everyone who can sign in. Each indexing operation
replaces that shared index; include every file that should remain searchable.
For a real organization deployment, remove the synthetic examples by unchecking
the demo-pack option when building the index. This is not a horizontally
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
