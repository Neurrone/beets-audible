import io
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

import pytest

from beetsplug import api


@pytest.fixture
def server(monkeypatch):
    """Queue responses for make_request() and record how long it sleeps between attempts."""

    class Server:
        def __init__(self):
            self.responses = []
            self.sleeps = []

        def urlopen(self, request, timeout):
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return io.BytesIO(response)

    server = Server()
    monkeypatch.setattr(api.request, "urlopen", server.urlopen)
    monkeypatch.setattr(api, "sleep", server.sleeps.append)
    return server


def http_error(code, **headers):
    return HTTPError("https://test", code, "error", {k.replace("_", "-"): v for k, v in headers.items()}, io.BytesIO())


def test_retries_server_errors_with_increasing_delay(server):
    server.responses = [http_error(500), http_error(500), b"ok"]

    assert api.make_request("https://test") == b"ok"
    assert 0 < server.sleeps[0] <= server.sleeps[1]


def test_waits_as_long_as_the_rate_limit_asks(server):
    server.responses = [http_error(429, retry_after="7"), b"ok"]

    assert api.make_request("https://test") == b"ok"
    assert server.sleeps == [8]


def test_retries_connection_errors(server):
    server.responses = [URLError("connection reset"), b"ok"]

    assert api.make_request("https://test") == b"ok"


def test_retries_incomplete_responses(server):
    server.responses = [IncompleteRead(b""), b"ok"]

    assert api.make_request("https://test") == b"ok"


def test_gives_up_after_three_attempts(server):
    server.responses = [http_error(500)] * 3

    with pytest.raises(HTTPError):
        api.make_request("https://test")


@pytest.mark.parametrize("code", [400, 404])
def test_does_not_retry_rejected_requests(server, code):
    server.responses = [http_error(code)]

    with pytest.raises(HTTPError) as error:
        api.make_request("https://test")
    assert server.sleeps == []
    assert error.value.fp.closed


@pytest.mark.parametrize("region", api.AUDIBLE_REGIONS)
def test_album_url_round_trips_to_its_region(region):
    assert api.get_audible_album_region(api.get_audible_album_url("B1", region)) == region


@pytest.mark.parametrize(
    ("url", "region"),
    [
        ("audible.com", "us"),
        ("https://www.audible.co.uk/pd/B1?ref=x", "uk"),
        ("https://example.com/pd/B1", None),
        ("", None),
        ("http://[invalid", None),
    ],
)
def test_region_of_other_urls(url, region):
    assert api.get_audible_album_region(url) == region
