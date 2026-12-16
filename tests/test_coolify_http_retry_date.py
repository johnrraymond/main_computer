"""Offline tests of the shared Coolify transport, including HTTP-date."""
from datetime import datetime, timezone
from io import BytesIO
from urllib.error import HTTPError

import pytest

from tools import coolify_client

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(('value', 'expected'), [
    ('17', 17.0), (' 2.5 ', 2.5), ('-5', 0.0), ('0', 0.0),
    ('Tue, 15 Dec 2026 12:00:17 GMT', 17.0),
    ('Tuesday, 15-Dec-26 12:00:17 GMT', 17.0),
    ('Tue Dec 15 12:00:17 2026', 17.0),
    ('Tuesday, 15-Dec-76 12:00:01 GMT', 0.0),
    ('Tuesday, 15-Dec-76 12:00:00 GMT', (datetime(2076, 12, 15, 12, tzinfo=timezone.utc) - NOW).total_seconds()),
    ('Sun Nov  6 08:49:37 1994', 0.0),
    ('Tue, 15 Dec 2026 11:59:59 GMT', 0.0),
    ('', None), ('garbage', None), ('Tue, 31 Nov 2026 12:00:17 GMT', None),
    ('Tue, 15 Dec 2026 24:00:00 GMT', None),
    ('Tue, 15 Dec 2026 12:00:17', None),
    ('Tue, 15 Dec 2026 12:00:17 PST', None),
    ('Tue, 15 Dec 2026 12:00.17 GMT', None),
])
def test_retry_after(value, expected):
    assert coolify_client.parse_retry_after(value, NOW) == expected


@pytest.mark.parametrize(('status', 'header', 'expected'), [
    (429, 'Tue, 15 Dec 2026 12:00:17 GMT', 17.0),
    (429, '17', 17.0), (429, 'bad', None), (429, None, None),
    (503, '17', None),
])
def test_client_retry_after(status, header, expected, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    def reject(request, *, timeout):
        headers = {} if header is None else {'Retry-After': header}
        raise HTTPError(request.full_url, status, 'rejected', headers, BytesIO(b'{"message":"rejected"}'))

    monkeypatch.setattr(coolify_client, 'datetime', Clock)
    monkeypatch.setattr(coolify_client.urllib.request, 'urlopen', reject)
    response = coolify_client.CoolifyClient('https://example.invalid', 'test').request('GET', '/test')
    assert response.status == status
    assert not response.ok
    assert response.retry_after_s == expected
    assert response.body == {'message': 'rejected'}
