import json
import unittest
import urllib.request
from contextlib import ExitStack
from email.message import Message
from io import BytesIO
from unittest.mock import patch
from urllib.response import addinfourl

import app


class GradingResponse(addinfourl):
    msg = "Mock grading response"


class GradingRequestTests(unittest.TestCase):
    endpoint = "https://grader.example/v1/chat/completions"
    mock_proof = "test-only"

    def setUp(self):
        self.redirects = {}
        self.requests = []
        mocks = ExitStack()
        self.addCleanup(mocks.close)
        mocks.enter_context(patch.object(app, "OLLAMA_KEY", self.mock_proof))
        mocks.enter_context(patch.object(urllib.request, "getproxies", return_value={}))
        mocks.enter_context(
            patch.object(
                urllib.request.HTTPHandler, "http_open", side_effect=self.respond
            )
        )
        mocks.enter_context(
            patch.object(
                urllib.request.HTTPSHandler, "https_open", side_effect=self.respond
            )
        )
        self.ftp_open = mocks.enter_context(
            patch.object(urllib.request.FTPHandler, "ftp_open")
        )
        self.file_open = mocks.enter_context(
            patch.object(urllib.request.FileHandler, "file_open")
        )

    def respond(self, request):
        self.requests.append((request.full_url, request.get_header("Authorization")))
        headers = Message()
        if request.full_url in self.redirects:
            headers["Location"] = self.redirects[request.full_url]
            return GradingResponse(BytesIO(), headers, request.full_url, 302)
        content = json.dumps({"verdict": "nailed", "score": 0.9, "feedback": "Good."})
        body = {"choices": [{"message": {"content": content}}]}
        return GradingResponse(
            BytesIO(json.dumps(body).encode()), headers, request.full_url, 200
        )

    def grade(self, url):
        with patch.object(app, "OLLAMA_URL", url):
            return app.ai_grade("Prompt", "My answer", "Reference", ["point"])

    def test_non_json_grader_content_falls_back_to_heuristic(self):
        body = {"choices": [{"message": {"content": "I cannot grade this answer."}}]}
        response = GradingResponse(
            BytesIO(json.dumps(body).encode()), Message(), self.endpoint, 200
        )
        with patch.object(
            urllib.request.HTTPSHandler, "https_open", return_value=response
        ):
            result = self.grade(self.endpoint)

        self.assertEqual(result["grader"], "heuristic")
        self.assertFalse(result["correct"])

    def test_http_and_https_endpoints_receive_authorization(self):
        for scheme in ("http", "https"):
            with self.subTest(scheme=scheme):
                url = f"{scheme}://grader.example/grade"
                self.assertEqual(self.grade(url)["grader"], app.GRADER_MODEL)
                self.assertEqual(self.requests[-1], (url, f"Bearer {self.mock_proof}"))

    def test_non_web_endpoints_fall_back_without_opening_a_request(self):
        for url in ("ftp://grader.example/grade", "file:///fixture", "https:///grade"):
            with self.subTest(url=url):
                self.assertEqual(self.grade(url)["grader"], "heuristic")
        self.assertEqual(self.requests, [])
        self.ftp_open.assert_not_called()
        self.file_open.assert_not_called()

    def test_same_origin_redirect_keeps_authorization(self):
        target = "https://grader.example:443/grade"
        self.redirects[self.endpoint] = target

        self.assertEqual(self.grade(self.endpoint)["grader"], app.GRADER_MODEL)
        proof = f"Bearer {self.mock_proof}"
        self.assertEqual(self.requests, [(self.endpoint, proof), (target, proof)])

    def test_cross_origin_redirect_drops_authorization(self):
        targets = (
            "https://other.example/grade",
            "http://grader.example/grade",
            "https://grader.example:444/grade",
        )
        for target in targets:
            with self.subTest(target=target):
                self.requests.clear()
                self.redirects[self.endpoint] = target
                self.assertEqual(self.grade(self.endpoint)["grader"], app.GRADER_MODEL)
                self.assertEqual(
                    self.requests,
                    [(self.endpoint, f"Bearer {self.mock_proof}"), (target, None)],
                )

    def test_non_web_redirect_falls_back_without_opening_the_target(self):
        for target in ("ftp://grader.example/grade", "file:///fixture"):
            with self.subTest(target=target):
                self.requests.clear()
                self.redirects[self.endpoint] = target
                self.assertEqual(self.grade(self.endpoint)["grader"], "heuristic")
                self.assertEqual(
                    self.requests, [(self.endpoint, f"Bearer {self.mock_proof}")]
                )
        self.ftp_open.assert_not_called()
        self.file_open.assert_not_called()
