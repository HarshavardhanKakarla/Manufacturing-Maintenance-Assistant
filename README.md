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
deployment. With no email-domain restriction, any Google account can sign in.
Only upload documents intended for every user of that deployment. Create a
separate deployment and storage for each organization; this starter does not
isolate multiple organizations inside one service.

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
   also set `APP_SERVICE_AUTH_ENABLED=true` and configured document
   administrators. Set `ALLOWED_EMAIL_DOMAIN` to restrict sign-in to one
   Workspace domain, or leave it blank to allow any Google account.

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
Google sign-in, a health check, and a Gunicorn startup command. With a blank
`ALLOWED_EMAIL_DOMAIN`, any Google account can sign in. Set that parameter to
restrict sign-in to one Workspace domain. All signed-in users can ask questions;
only explicitly configured document admins can replace that deployment's
knowledge base. Deploy a separate App Service and resource group for each
organization.

Set up a Google OAuth client for the organization's Workspace first and
register this callback:

```text
https://<app-name>.azurewebsites.net/.auth/login/google/callback
```

The manual workflow at `.github/workflows/deploy-organization.yml` provisions
the app and deploys the current branch. Merge this workflow into the default
branch before it can be run from GitHub Actions. For every organization, create
a GitHub Environment (for example `customer-acme`) and configure:

- **Environment variables:** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and
  `AZURE_SUBSCRIPTION_ID` for an Azure workload identity federation setup.
- **Environment secrets:** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `OPENAI_API_KEY`, `FLASK_SECRET_KEY`, and `DOCUMENT_ADMIN_EMAILS` (a
  comma-separated list of that organization's document administrators).

Configure an Azure federated credential for the repository and environment,
and grant its identity Contributor access only to that organization's resource
group. Create the resource group before running the workflow. From **Actions →
Deploy organization instance → Run workflow**, select that GitHub Environment
and provide its Azure resource group, globally unique App Service name, region,
and optionally a Workspace email domain (leave blank for any Google account).
Generate a unique Flask key with
`python -c "import secrets; print(secrets.token_urlsafe(64))"`; never commit
secrets to a parameter file or source.

The deployment uses a single App Service instance and SQLite on App Service
persistent storage. All signed-in users share the same index, so only upload
documents intended for everyone in that organization. Each indexing operation
replaces that organization's index; include every file that should remain
searchable.
For a real organization deployment, remove the synthetic examples by unchecking
the demo-pack option when building the index. This is not a horizontally
scalable database setup. Configure and test
backups for `/home/data/assistant.sqlite3`; migrate to a managed database and
object storage before scaling out or handling high availability requirements.
Before real-world use, also establish operational monitoring, backup/restore
procedures, retention rules, and a reviewed set of evaluation questions.

Google sign-in is enforced by Azure App Service Authentication; the application
checks the email domain only when `ALLOWED_EMAIL_DOMAIN` is set. Production
startup intentionally fails closed if authentication, trusted hosts, an admin
allowlist, or the OpenAI and Flask secrets are missing.
