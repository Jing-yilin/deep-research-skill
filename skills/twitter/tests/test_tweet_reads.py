import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import get_tweet
import get_user_tweets
import search_tweets
import twitter_api


class TweetReads(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"BLIPBIRD_API_KEY": "new"}, clear=True))
        self.enterContext(patch("urllib.request.urlopen", side_effect=AssertionError("live request")))
        self.open = self.enterContext(patch("urllib.request.OpenerDirector.open"))
        self.enterContext(redirect_stderr(io.StringIO()))

    def run_cli(self, script, args, payload):
        self.open.return_value = io.BytesIO(json.dumps(payload).encode())
        with patch.object(sys, "argv", ["test", *args]), redirect_stdout(io.StringIO()) as out:
            script.main()
        return out.getvalue()

    def test_timeline_reads_nested_posts_and_top_level_cursor(self):
        output = self.run_cli(get_user_tweets, ["example", "--limit", "1"], {
            "data": {"tweets": [{"id": "42", "text": "first"}, {"id": "43", "text": "second"}]},
            "has_next_page": True, "next_cursor": "a+b/=",
        })
        self.assertIn("first", output)
        self.assertNotIn("second", output)
        self.assertIn("next_cursor: a+b/=", output)
        self.assertIn("userName=example", self.open.call_args.args[0].full_url)

    def test_search_uses_only_its_key_and_preserves_cursor(self):
        os.environ["TWITTERAPI_API_KEY"] = "legacy"
        self.run_cli(search_tweets, ["x & y", "--cursor", "a+b/="], {"tweets": []})
        request = self.open.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual(url.netloc, "api.blipbird.com")
        self.assertEqual(parse_qs(url.query)["cursor"], ["a+b/="])
        self.assertEqual(request.get_header("X-api-key"), "new")
        self.assertNotIn("X-api-key", request.headers)

    def test_tweet_ids_share_one_request(self):
        self.run_cli(get_tweet, ["12", "34"], {"tweets": []})
        self.open.assert_called_once()
        self.assertIn("tweet_ids=12%2C34", self.open.call_args.args[0].full_url)

    def test_unmigrated_command_never_uses_new_key(self):
        with self.assertRaises(SystemExit):
            twitter_api.api_get("space", {"spaceId": "1"})
        self.open.assert_not_called()

    def test_legacy_timeline_keeps_flat_response(self):
        os.environ.clear()
        os.environ["TWITTERAPI_API_KEY"] = "legacy"
        output = self.run_cli(get_user_tweets, ["example"], {"tweets": [{"id": "42", "text": "flat"}]})
        self.assertIn("flat", output)
        self.assertEqual(self.open.call_args.args[0].host, "api.twitterapi.io")

    def test_error_is_not_a_successful_empty_search(self):
        with self.assertRaises(SystemExit) as error:
            self.run_cli(search_tweets, ["test"], {"status": "error", "tweets": []})
        self.assertNotEqual(error.exception.code, 0)
        self.open.assert_called_once()
