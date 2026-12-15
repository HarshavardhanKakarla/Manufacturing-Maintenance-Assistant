import base64
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from app import app, load_demo_sources
from maintenance_assistant import extract_documents


class FlaskAppTests(unittest.TestCase):
    def setUp(self) -> None:
        app.config["TESTING"] = True
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["_csrf_token"] = "test-csrf-token"

    def post_data(self, **data):
        return {"_csrf_token": "test-csrf-token", **data}

    def test_home_page_loads(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Workwise AI", response.data)
        self.assertIn(b"Include synthetic demo documents", response.data)

    def test_demo_pack_contains_labeled_synthetic_workplace_documents(self) -> None:
        sources = load_demo_sources()
        names = {name for name, _content in sources}
        self.assertEqual(
            names,
            {
                "workwise-ai-guide.md",
                "northstar-it-support.md",
                "northstar-new-starter-faq.md",
                "northstar-customer-support.md",
            },
        )
        self.assertTrue(
            all(b"Synthetic demo content" in content for _name, content in sources)
        )
        documents = extract_documents(sources)
        self.assertEqual({document.source for document in documents}, names)
        self.assertTrue(all(document.text for document in documents))

    def test_health_endpoint_is_available(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok"})

    def test_asking_without_index_redirects_with_message(self) -> None:
        response = self.client.post(
            "/ask",
            data=self.post_data(question="What do the documents say?"),
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Index the documents before asking", response.data)

    def test_index_requires_api_key(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            response = self.client.post(
                "/index", data=self.post_data(), follow_redirects=True
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Set OPENAI_API_KEY", response.data)

    def test_index_rejects_empty_selection_without_replacing_knowledge_base(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            response = self.client.post(
                "/index",
                data=self.post_data(),
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Choose the sample pack or upload at least one document",
            response.data,
        )

    def test_rejects_unsupported_upload_type(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            response = self.client.post(
                "/index",
                data=self.post_data(
                    documents=(BytesIO(b"example"), "manual.docx")
                ),
                content_type="multipart/form-data",
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Unsupported file type", response.data)

    def test_post_requires_csrf_token(self) -> None:
        response = self.client.post("/ask", data={"question": "Question"})
        self.assertEqual(response.status_code, 400)

    def test_app_service_auth_rejects_users_outside_workspace_domain(self) -> None:
        principal = base64.b64encode(
            json.dumps(
                {
                    "user_claims": [
                        {"typ": "email", "val": "person@outside.example"}
                    ]
                }
            ).encode()
        ).decode()
        with (
            patch("app.APP_SERVICE_AUTH_ENABLED", True),
            patch("app.ALLOWED_EMAIL_DOMAIN", "company.example"),
        ):
            response = self.client.get(
                "/", headers={"X-MS-CLIENT-PRINCIPAL": principal}
            )
        self.assertEqual(response.status_code, 401)

    def test_app_service_auth_allows_any_domain_when_no_domain_is_configured(self) -> None:
        principal = base64.b64encode(
            json.dumps(
                {
                    "user_claims": [
                        {"typ": "email", "val": "person@outside.example"}
                    ]
                }
            ).encode()
        ).decode()
        with (
            patch("app.APP_SERVICE_AUTH_ENABLED", True),
            patch("app.ALLOWED_EMAIL_DOMAIN", ""),
        ):
            response = self.client.get(
                "/", headers={"X-MS-CLIENT-PRINCIPAL": principal}
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Signed in as person@outside.example", response.data)

    def test_app_service_auth_rejects_missing_identity(self) -> None:
        with (
            patch("app.APP_SERVICE_AUTH_ENABLED", True),
            patch("app.ALLOWED_EMAIL_DOMAIN", "company.example"),
        ):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 401)

    def test_app_service_auth_accepts_workspace_user(self) -> None:
        principal = base64.b64encode(
            json.dumps(
                {
                    "user_claims": [
                        {"typ": "email", "val": "person@company.example"}
                    ]
                }
            ).encode()
        ).decode()
        with (
            patch("app.APP_SERVICE_AUTH_ENABLED", True),
            patch("app.ALLOWED_EMAIL_DOMAIN", "company.example"),
        ):
            response = self.client.get(
                "/", headers={"X-MS-CLIENT-PRINCIPAL": principal}
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Signed in as person@company.example", response.data)

    def test_only_document_admins_can_replace_the_index(self) -> None:
        principal = base64.b64encode(
            json.dumps(
                {
                    "user_claims": [
                        {"typ": "email", "val": "person@company.example"}
                    ]
                }
            ).encode()
        ).decode()
        with (
            patch("app.APP_ENV", "production"),
            patch("app.APP_SERVICE_AUTH_ENABLED", True),
            patch("app.ALLOWED_EMAIL_DOMAIN", "company.example"),
            patch("app.DOCUMENT_ADMIN_EMAILS", {"admin@company.example"}),
        ):
            response = self.client.post(
                "/index",
                data=self.post_data(),
                headers={"X-MS-CLIENT-PRINCIPAL": principal},
            )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
