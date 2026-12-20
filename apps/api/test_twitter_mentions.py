import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

with patch.dict(os.environ, {}, clear=True), patch("dotenv.load_dotenv"):
    import portal_server as portal


def page(**fields):
    return io.BytesIO(json.dumps(fields).encode())


class MentionTests(unittest.TestCase):
    @patch("urllib.request.urlopen")
    def test_poll_window_and_repeated_cursor(self, send):
        send.side_effect = [
            page(tweets=[{"id": "1"}], next_cursor="c+", has_next_page=True),
            page(tweets=[{"id": "2"}], next_cursor="c+", has_next_page=True),
        ]
        with patch.multiple(portal, TWITTER_MENTIONS_MAX_PAGES=3,
                            TWITTER_MENTIONS_PROVIDER="blipbird", BLIPBIRD_API_KEY="new",
                            TWITTERAPI_IO_KEY="legacy"):
            result = portal.fetch_twitter_mentions_for_account("team", 123)
        self.assertEqual(result, ("team", [{"id": "1"}, {"id": "2"}]))
        self.assertEqual(send.call_count, 2)
        for idx, call in enumerate(send.call_args_list):
            request = call.args[0]
            url = urlsplit(request.full_url)
            self.assertEqual((url.netloc, url.path), ("api.blipbird.com", "/twitter/user/mentions"))
            expected = {"userName": ["team"], "sinceTime": ["123"]}
            if idx:
                expected["cursor"] = ["c+"]
            self.assertEqual(parse_qs(url.query), expected)
            self.assertEqual(request.get_header("X-api-key"), "new")
            self.assertNotIn("X-api-key", request.headers)

    @patch("urllib.request.urlopen")
    def test_legacy_default_and_page_cap(self, send):
        send.return_value = page(tweets=[], has_next_page=True, next_cursor="c")
        with patch.multiple(portal, BLIPBIRD_API_KEY="unused", TWITTERAPI_IO_KEY="legacy"):
            portal.fetch_twitter_mentions_for_account("team", 1)
        send.assert_called_once()
        request = send.call_args.args[0]
        self.assertEqual(urlsplit(request.full_url).netloc, "api.twitterapi.io")
        self.assertEqual(request.get_header("X-api-key"), "legacy")

    @patch("urllib.request.urlopen")
    def test_no_cross_provider_fallback_or_false_success(self, send):
        with patch.multiple(portal, TWITTER_MENTIONS_PROVIDER="blipbird", TWITTERAPI_IO_KEY="legacy"):
            self.assertFalse(portal.trigger_twitter_mentions_poll())
            send.assert_not_called()
            with patch.object(portal, "BLIPBIRD_API_KEY", "new"):
                send.side_effect = [
                    page(status="error"), page(status="success"),
                    urllib.error.HTTPError("https://example.org", 429, "limited", None, None),
                ]
                for error in (RuntimeError, RuntimeError, portal.TwitterMentionsRateLimited):
                    with self.assertRaises(error):
                        portal.fetch_twitter_mentions_for_account("team", 1)
                self.assertEqual(send.call_count, 3)
