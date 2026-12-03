from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, quote_plus, unquote, unquote_plus, urlencode, urlparse, urlsplit
from urllib.request import Request, urlopen
import os


def main():
    base = os.getenv("B03_HTTP_BASE")
    tls = os.getenv("B03_TLS_BASE")
    wrong = os.getenv("B03_TLS_WRONG_HOST")
    untrusted = os.getenv("B03_TLS_UNTRUSTED")
    assert _url_host_port("https://Example.COM:444/path") == ("example.com", 444)
    assert _url_host_port("http://example.com/") == ("example.com", 80)
    parts = urlparse("https://Example.COM:444/a;b?x=1#f")
    assert parts.scheme == "https"
    assert parts.netloc == "Example.COM:444"
    assert parts.path == "/a"
    assert parts.params == "b"
    assert parts.query == "x=1"
    assert parts.fragment == "f"
    assert urlsplit("/a;b?q=x").path == "/a;b"
    assert parse_qs("x=a+b&x=%2F&empty=&bad") == {"x": ["a b", "/"]}
    assert parse_qs("x=&empty", keep_blank_values=True) == {"x": [""], "empty": [""]}
    assert quote("a b/+") == "a%20b/%2B"
    assert quote_plus("a b/+") == "a+b%2F%2B"
    assert unquote("a%20b%2F") == "a b/"
    assert unquote_plus("a+b%2F") == "a b/"
    assert urlencode({"name": "a b", "n": 42}) == "name=a+b&n=42"
    req = Request(base + "/echo", data=b"a\x00bc", headers={"X-B03": "yes", "Content-Type": "application/octet-stream"}, method="POST")
    with urlopen(req, timeout=3.0) as response:
        assert response.status == 200
        assert response.headers.get("x-result") == "yes"
        assert response.headers.get_all("X-TAG") == ["one", "two"]
        assert response.getcode() == 200
        assert response.read(2) == b"a\x00"
        assert response.read() == b"bc"
        assert response.read() == b""
    caught = False
    try:
        with urlopen(base + "/error", timeout=3.0) as response:
            assert False
    except HTTPError as exc:
        assert exc.code == 403
        assert exc.headers.get("X-Result") == "denied"
        assert exc.read() == b"denied"
        caught = True
    assert caught
    with urlopen(tls + "/ok", timeout=3.0) as response:
        assert response.read() == b"tls-ok"
    for url in [wrong, untrusted]:
        caught = False
        try:
            with urlopen(url + "/ok", timeout=3.0) as response:
                assert False
        except URLError:
            caught = True
        assert caught
    caught = False
    try:
        with urlopen(base + "/slow", timeout=0.1) as response:
            response.read()
    except (URLError, TimeoutError, OSError):
        caught = True
    assert caught
    print("B03_OUTBOUND_URL_PASS")


if __name__ == "__main__":
    main()
