from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate
from io import BytesIO
import json
from urllib.error import HTTPError, URLError
import unittest
from unittest.mock import patch

from backend import release_channel as channel
from backend.app_lifecycle import verificar_release_estavel


def response(data, **headers):
    result = BytesIO(json.dumps(data).encode())
    result.headers = headers
    return result


def error(code, headers=None, body=b"", url=channel.RELEASE_ENDPOINT):
    return HTTPError(url, code, "error", headers or {}, BytesIO(body))


class ReleaseChannelTests(unittest.TestCase):
    def setUp(self):
        self.cache = channel.ReleaseChannel()
        self.now = 1_800_000_000
        self.monotonic = 20
        self.enterContext(patch.object(channel.time, "time", lambda: self.now))
        self.enterContext(patch.object(channel.time, "monotonic", lambda: self.monotonic))
        self.open = self.enterContext(patch.object(channel, "_open"))
        self.enterContext(patch("backend.app_lifecycle.CHANNEL", self.cache))
        self.enterContext(patch("backend.app_lifecycle.platform.system", return_value="Windows"))
        self.enterContext(patch("backend.app_lifecycle.platform.machine", return_value="x86_64"))
        self.name = "DCA-Monitor-v1.1.1-Windows-x64.zip"
        self.location = channel.RELEASE_PAGE.replace("/latest", "/tag/v1.1.1")
        self.release = {
            "tag_name": "v1.1.1", "draft": False, "prerelease": False,
            "assets": [{
                "name": self.name, "browser_download_url": self.location.replace("/tag/", "/download/") + "/" + self.name,
                "digest": "sha256:" + "a" * 64, "size": 4096,
            }],
        }

    def check(self, version="1.0.2"):
        return verificar_release_estavel(versao_atual=version)

    def redirect(self, location):
        return error(302, {"Location": location}, url=channel.RELEASE_PAGE)

    def test_concurrent_checks_share_cache_and_304_reuses_metadata(self):
        self.open.side_effect = [
            response(self.release, ETag='"release"'),
            error(304),
        ]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.check(), range(12)))
        self.assertTrue(all(result["download_disponivel"] for result in results))
        self.assertFalse(self.check("1.1.1")["download_disponivel"])
        self.open.assert_called_once()
        self.monotonic += channel.CACHE_SECONDS
        self.assertTrue(self.check()["download_disponivel"])
        self.assertEqual(self.open.call_args.args[0].get_header("If-none-match"), '"release"')
        self.assertEqual(self.open.call_count, 2)

    def test_403_primary_limit_waits_until_reset_without_serving_stale_download(self):
        self.open.side_effect = [
            response(self.release),
            error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(self.now + 900)}),
            self.redirect(self.location),
            response(self.release),
        ]
        self.assertTrue(self.check()["download_disponivel"])
        self.monotonic += channel.CACHE_SECONDS
        result = self.check()
        self.assertEqual(result["estado"], "limite_api")
        self.assertIn("HTTP 403", result["mensagem"])
        self.assertIn("cota", result["mensagem"])
        self.assertEqual(result["versao_publicada"], "1.1.1")
        self.assertEqual(result["pagina"], channel.RELEASE_PAGE)
        self.assertFalse(result["download_disponivel"])
        self.assertEqual(self.open.call_args.args[0].get_method(), "HEAD")
        self.monotonic += 899
        self.assertEqual(self.check(), result)
        self.assertEqual(self.open.call_count, 3)
        self.monotonic += 1
        self.assertTrue(self.check()["download_disponivel"])

    def test_429_retry_after_accepts_http_date(self):
        self.open.side_effect = [
            error(429, {"Retry-After": formatdate(self.now + 120, usegmt=True)}),
            self.redirect(self.location),
            response(self.release),
        ]
        result = self.check()
        self.assertEqual(result["estado"], "limite_api")
        self.assertIn("HTTP 429", result["mensagem"])
        self.monotonic += 119
        self.assertEqual(self.check(), result)
        self.monotonic += 1
        self.assertTrue(self.check()["download_disponivel"])

    def test_secondary_limit_evidence_and_numeric_retry_after(self):
        self.open.side_effect = [
            error(403, {"Retry-After": "180"}),
            URLError("unavailable"),
            response(self.release),
        ]
        result = self.check()
        self.assertEqual(result["estado"], "limite_api")
        self.monotonic += 179
        self.assertEqual(self.check(), result)
        self.monotonic += 1
        self.assertTrue(self.check()["download_disponivel"])
        with error(403, body=b'{"message":"You have exceeded a secondary rate limit"}') as exc:
            self.assertEqual(channel.http_problem(exc)[0], "limite_api")

    def test_bare_403_does_not_claim_rate_limit(self):
        self.open.side_effect = [error(403), self.redirect(self.location)]
        result = self.check()
        self.assertEqual(result["estado"], "acesso_negado")
        self.assertIn("HTTP 403", result["mensagem"])
        self.assertFalse(result["download_disponivel"])
        self.assertEqual(result["pagina"], channel.RELEASE_PAGE)

    def test_fallback_rejects_redirects_outside_canonical_stable_release(self):
        for location in (
            "https://example.com/tiolusystems/dca-desktop-monitor/releases/tag/v1.1.1",
            "http://github.com/tiolusystems/dca-desktop-monitor/releases/tag/v1.1.1",
            "https://github.com/other/dca-desktop-monitor/releases/tag/v1.1.1",
            self.location + "-rc1",
            self.location + "?redirect=other",
        ):
            with self.subTest(location=location):
                self.open.side_effect = [URLError("offline"), self.redirect(location)]
                self.monotonic += channel.RETRY_SECONDS
                result = self.check()
                self.assertEqual(result["estado"], "offline")
                self.assertNotIn("versao_publicada", result)
                self.assertFalse(result["download_disponivel"])
                self.assertEqual(result["pagina"], channel.RELEASE_PAGE)

    def test_404_is_cached_without_web_request(self):
        self.open.side_effect = error(404)
        self.assertEqual(self.check()["estado"], "sem_release")
        self.assertEqual(self.check()["pagina"], channel.RELEASE_PAGE)
        self.open.assert_called_once()

    def test_success_with_exhausted_quota_waits_for_reset(self):
        self.open.side_effect = [
            response(self.release, **{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(self.now + 600)}),
            response(self.release),
        ]
        self.assertTrue(self.check()["download_disponivel"])
        self.monotonic += 599
        self.assertTrue(self.check()["download_disponivel"])
        self.open.assert_called_once()
        self.monotonic += 1
        self.assertTrue(self.check()["download_disponivel"])
        self.assertEqual(self.open.call_count, 2)
