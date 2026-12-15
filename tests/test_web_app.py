import base64
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from app import app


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
        self.assertIn(b"Manufacturing Maintenance Assistant", response.data)

    def test_health_endpoint_is_available(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok"})

    def test_asking_without_index_redirects_with_message(self) -> None:
        response = self.client.post(
            "/ask",
            data=self.post_data(question="What does the manual say?"),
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

    def test_app_service_auth_accepts_users_from_any_email_domain(self) -> None:
        principal = base64.b64encode(
            json.dumps(
                {
                    "user_claims": [
                        {"typ": "email", "val": "person@outside.example"}
                    ]
                }
            ).encode()
        ).decode()
        with patch("app.APP_SERVICE_AUTH_ENABLED", True):
            response = self.client.get(
                "/", headers={"X-MS-CLIENT-PRINCIPAL": principal}
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Signed in as person@outside.example", response.data)

    def test_app_service_auth_rejects_missing_identity(self) -> None:
        with patch("app.APP_SERVICE_AUTH_ENABLED", True):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 401)

    def test_app_service_auth_accepts_email_from_principal_name(self) -> None:
        principal = base64.b64encode(
            json.dumps({"user_claims": []}).encode()
        ).decode()
        with patch("app.APP_SERVICE_AUTH_ENABLED", True):
            response = self.client.get(
                "/",
                headers={
                    "X-MS-CLIENT-PRINCIPAL": principal,
                    "X-MS-CLIENT-PRINCIPAL-NAME": "person@example.net",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Signed in as person@example.net", response.data)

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
            patch("app.DOCUMENT_ADMIN_EMAILS", {"admin@example.com"}),
        ):
            response = self.client.post(
                "/index",
                data=self.post_data(),
                headers={"X-MS-CLIENT-PRINCIPAL": principal},
            )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
