from unittest import mock

import requests
from django.test import SimpleTestCase

from src.services.telegram_bot.api import TelegramAPI

TOKEN = "123456789:" + "A" * 35


def response(status_code=200, payload=None):
    answer = mock.Mock()
    answer.status_code = status_code
    answer.content = b"{}"
    answer.json.return_value = payload if payload is not None else {"ok": status_code == 200, "result": True}
    return answer


def api_with(answer=None, error=None, token=TOKEN):
    session = mock.Mock()
    if error is not None:
        session.post.side_effect = error
    else:
        session.post.return_value = answer
    return TelegramAPI(session=session, token_getter=lambda: token), session


class TelegramAPIKindTests(SimpleTestCase):
    def kind_of(self, status, description="", **extra):
        api, _ = api_with(response(status, {"ok": False, "description": description, **extra}))
        return api.send_message(1, "x")

    def test_ok(self):
        api, session = api_with(response(200, {"ok": True, "result": [{"update_id": 5}]}))
        result = api.get_updates(offset=1)
        self.assertTrue(result.ok)
        self.assertEqual(result.kind, "ok")
        self.assertEqual(result.data, [{"update_id": 5}])
        self.assertEqual(session.post.call_args.kwargs["timeout"], (5, 35))

    def test_every_error_kind(self):
        cases = {
            (403, "Forbidden: bot was blocked by the user"): "blocked",
            (400, "Bad Request: chat not found"): "chat_not_found",
            (400, "Bad Request: message is not modified: specified new message content"): "not_modified",
            (400, "Bad Request: query is too old and response timeout expired"): "query_too_old",
            (400, "Bad Request: can't parse entities"): "bad_request",
            (401, "Unauthorized"): "unauthorized",
            (409, "Conflict: terminated by other getUpdates request"): "conflict",
            (500, "Internal Server Error"): "server",
            (502, ""): "server",
            (413, "Request Entity Too Large"): "too_large",
        }
        for (status, description), kind in cases.items():
            with self.subTest(kind=kind):
                result = self.kind_of(status, description)
                self.assertFalse(result.ok)
                self.assertEqual(result.kind, kind)
                self.assertTrue(result.message_uz)
                if description:
                    self.assertNotIn(description, result.message_uz)

    def test_too_many_reads_retry_after(self):
        result = self.kind_of(429, "Too Many Requests: retry after 17", parameters={"retry_after": 17})
        self.assertEqual(result.kind, "too_many")
        self.assertEqual(result.retry_after, 17)

    def test_network_errors_never_raise_or_leak_token(self):
        for error in (requests.ConnectTimeout(f"https://api.telegram.org/bot{TOKEN}/x"),
                      requests.ReadTimeout("read"), requests.ConnectionError(f"bot{TOKEN}"), RuntimeError("x")):
            with self.subTest(error=type(error).__name__):
                api, _ = api_with(error=error)
                result = api.send_message(1, "x")
                self.assertEqual(result.kind, "network")
                self.assertNotIn(TOKEN, result.message_uz)
                self.assertNotIn("api.telegram.org", result.message_uz)

    def test_no_token(self):
        api, session = api_with(response(200), token="")
        result = api.send_message(1, "x")
        self.assertEqual(result.kind, "no_token")
        session.post.assert_not_called()

    def test_token_is_read_again_on_refresh(self):
        tokens = iter([TOKEN, "987654321:" + "B" * 35])
        session = mock.Mock()
        session.post.return_value = response(200)
        api = TelegramAPI(session=session, token_getter=lambda: next(tokens))
        api.refresh_token()
        api.send_message(1, "x")
        api.refresh_token()
        api.send_message(1, "x")
        urls = [call.args[0] for call in session.post.call_args_list]
        self.assertIn("123456789:", urls[0])
        self.assertIn("987654321:", urls[1])

    def test_timeouts(self):
        api, session = api_with(response(200))
        api.send_message(1, "x")
        self.assertEqual(session.post.call_args.kwargs["timeout"], (5, 20))
        with mock.patch("builtins.open", mock.mock_open(read_data=b"%PDF")):
            api.send_document(1, "/tmp/x.pdf", "cap")
        self.assertEqual(session.post.call_args.kwargs["timeout"], (5, 60))

    def test_missing_document_file(self):
        api, session = api_with(response(200))
        result = api.send_document(1, "/nonexistent/file.pdf", "cap")
        self.assertFalse(result.ok)
        session.post.assert_not_called()
