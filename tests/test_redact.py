import re

from usb import redact


def test_redacts_and_is_stable():
    r = redact.Redactor(enabled=True)
    key = "sk-abcdef0123456789abcdefABCDxyz"
    out1 = r.redact("token is " + key)
    out2 = r.redact("again " + key)
    assert key not in out1
    p1 = re.search(r"⟦[A-Z_]+:\d+⟧", out1).group(0)
    p2 = re.search(r"⟦[A-Z_]+:\d+⟧", out2).group(0)
    assert p1 == p2  # same secret -> same placeholder


def test_distinct_secrets_distinct_placeholders():
    r = redact.Redactor(enabled=True)
    out = r.redact("a AKIAAAAAAAAAAAAAAAAA b AKIABBBBBBBBBBBBBBBB")
    phs = set(re.findall(r"⟦AWS_KEY:\d+⟧", out))
    assert len(phs) == 2


def test_disabled_passthrough():
    r = redact.Redactor(enabled=False)
    secret = "password=hunter2"
    assert r.redact(secret) == secret
