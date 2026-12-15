import base64
import hmac
import json
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from openai import OpenAI, OpenAIError
from werkzeug.utils import secure_filename

from assistant_store import get_index, has_index, initialize_store, replace_index
from maintenance_assistant import (
    DocumentProcessingError,
    answer_question,
    chunk_documents,
    embed_texts,
    extract_documents,
)

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DEMO_DOCUMENTS_DIR = ROOT / "data" / "demo"
CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-4.1-mini")
EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
APP_ENV = os.getenv("APP_ENV", "development").lower()
APP_SERVICE_AUTH_ENABLED = os.getenv("APP_SERVICE_AUTH_ENABLED", "").lower() == "true"
ALLOWED_EMAIL_DOMAIN = os.getenv("ALLOWED_EMAIL_DOMAIN", "").lower().lstrip("@")
DOCUMENT_ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.getenv("DOCUMENT_ADMIN_EMAILS", "").split(",")
    if email.strip()
}
DATABASE_PATH = Path(
    os.getenv("DATABASE_PATH", str(ROOT / "instance" / "assistant.sqlite3"))
)

if APP_ENV == "production":
    if not os.getenv("FLASK_SECRET_KEY"):
        raise RuntimeError("FLASK_SECRET_KEY must be configured in production.")
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY must be configured in production.")
    if (
        not APP_SERVICE_AUTH_ENABLED
        or not ALLOWED_EMAIL_DOMAIN
        or not DOCUMENT_ADMIN_EMAILS
    ):
        raise RuntimeError(
            "Production requires App Service authentication and "
            "ALLOWED_EMAIL_DOMAIN and at least one DOCUMENT_ADMIN_EMAILS address."
        )

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SECURE"] = APP_ENV == "production"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 8
if APP_ENV == "production":
    trusted_hosts = [
        host.strip()
        for host in os.getenv("TRUSTED_HOSTS", os.getenv("WEBSITE_HOSTNAME", "")).split(
            ","
        )
        if host.strip()
    ]
    if not trusted_hosts:
        raise RuntimeError("TRUSTED_HOSTS must be configured in production.")
    app.config["TRUSTED_HOSTS"] = trusted_hosts
initialize_store(DATABASE_PATH)


def load_demo_sources() -> list[tuple[str, bytes]]:
    return [
        (path.name, path.read_bytes())
        for path in sorted(DEMO_DOCUMENTS_DIR.glob("*.md"))
    ]


def get_authenticated_user() -> str | None:
    if not APP_SERVICE_AUTH_ENABLED and APP_ENV != "production":
        return "local-developer"

    principal = request.headers.get("X-MS-CLIENT-PRINCIPAL")
    if not principal:
        return None
    try:
        claims = json.loads(base64.b64decode(principal, validate=True))
    except (ValueError, json.JSONDecodeError):
        logger.warning("App Service supplied an invalid client principal")
        return None
    if not isinstance(claims, dict):
        return None
    user_claims = claims.get("user_claims", claims.get("claims"))
    if not isinstance(user_claims, list):
        return None

    email = None
    for claim in user_claims:
        if not isinstance(claim, dict):
            continue
        claim_type = claim.get("typ", "")
        if not isinstance(claim_type, str):
            continue
        claim_type = claim_type.lower()
        if claim_type in {
            "email",
            "emails",
            "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
        }:
            claim_value = claim.get("val", "")
            if isinstance(claim_value, str):
                email = claim_value.strip().lower()
            break
    if not email:
        principal_name = request.headers.get("X-MS-CLIENT-PRINCIPAL-NAME", "")
        email = principal_name.strip().lower()
    if not email:
        return None
    if APP_SERVICE_AUTH_ENABLED or APP_ENV == "production":
        if "@" not in email or email.rsplit("@", 1)[1] != ALLOWED_EMAIL_DOMAIN:
            return None
    return email


@app.before_request
def enforce_authentication_and_csrf():
    if request.endpoint == "health":
        return None

    user = get_authenticated_user()
    if user is None:
        abort(401)
    session["user"] = user
    session.permanent = True

    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    if request.method == "POST":
        submitted_token = request.form.get("_csrf_token", "")
        if not hmac.compare_digest(session["_csrf_token"], submitted_token):
            abort(400, description="Invalid or missing CSRF token.")
    return None


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
    )
    response.headers.setdefault("Cache-Control", "no-store")
    return response


def can_manage_documents(user: str | None) -> bool:
    if APP_ENV != "production":
        return True
    return user in DOCUMENT_ADMIN_EMAILS


@app.get("/")
def home():
    return render_template(
        "index.html",
        index_ready=has_index(DATABASE_PATH),
        user=session.get("user"),
        can_manage_documents=can_manage_documents(session.get("user")),
    )


@app.get("/healthz")
def health():
    has_index(DATABASE_PATH)
    return jsonify(status="ok"), 200


@app.post("/index")
def index_documents():
    if not can_manage_documents(session.get("user")):
        abort(403)

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        flash("Set OPENAI_API_KEY in your environment or a local .env file.", "error")
        return redirect(url_for("home"))

    include_demo_docs = request.form.get("include_demo_docs") == "on"
    sources = load_demo_sources() if include_demo_docs else []
    for uploaded in request.files.getlist("documents"):
        if not uploaded.filename:
            continue
        filename = secure_filename(uploaded.filename)
        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            flash(
                f"Unsupported file type for '{filename}'. Use PDF, TXT, or MD.",
                "error",
            )
            return redirect(url_for("home"))
        sources.append((filename, uploaded.read()))

    if not sources:
        flash(
            "Choose the sample pack or upload at least one document to index.",
            "error",
        )
        return redirect(url_for("home"))

    try:
        documents = extract_documents(sources)
        chunks = chunk_documents(documents)
        if not chunks:
            raise DocumentProcessingError(
                "No readable text was found in the selected documents."
            )

        client = OpenAI(api_key=api_key)
        vectors = embed_texts(
            client,
            [chunk.text for chunk in chunks],
            EMBEDDING_MODEL,
        )
        replace_index(DATABASE_PATH, chunks, vectors)
        flash(
            f"Indexed {len(chunks)} passages from {len(sources)} document(s).",
            "success",
        )
    except (DocumentProcessingError, OpenAIError, OSError, ValueError):
        logger.exception("Could not index documents")
        flash("Could not index documents. Check the application logs.", "error")

    return redirect(url_for("home"))


@app.errorhandler(413)
def request_too_large(_error):
    return (
        render_template(
            "index.html",
            index_ready=has_index(DATABASE_PATH),
            user=session.get("user"),
            can_manage_documents=can_manage_documents(session.get("user")),
            error="The upload is too large. Keep the combined file size under 16 MB.",
        ),
        413,
    )


@app.post("/ask")
def ask():
    chunks, vectors = get_index(DATABASE_PATH)
    if not chunks:
        flash("Index the documents before asking a question.", "error")
        return redirect(url_for("home"))

    question = request.form.get("question", "").strip()
    if not question:
        flash("Enter a question before asking.", "error")
        return redirect(url_for("home"))
    if len(question) > 2000:
        flash("Keep questions under 2,000 characters.", "error")
        return redirect(url_for("home"))

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        flash("The AI service is not configured. Contact your administrator.", "error")
        return redirect(url_for("home"))

    try:
        answer, sources = answer_question(
            client=OpenAI(api_key=api_key),
            chunks=chunks,
            vectors=vectors,
            question=question,
            embedding_model=EMBEDDING_MODEL,
            chat_model=CHAT_MODEL,
        )
        return render_template(
            "index.html",
            index_ready=True,
            user=session.get("user"),
            can_manage_documents=can_manage_documents(session.get("user")),
            question=question,
            answer=answer,
            sources=sources,
        )
    except OpenAIError as error:
        logger.exception("OpenAI request failed")
        flash("The AI service request failed. Please try again later.", "error")
        return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
