import pytest


@pytest.fixture(autouse=True)
def usb_home(tmp_path, monkeypatch):
    """Isolate every test in a fresh data home."""
    monkeypatch.setenv("USB_HOME", str(tmp_path / "usb"))
    from usb import store
    store.init_db()
    yield
