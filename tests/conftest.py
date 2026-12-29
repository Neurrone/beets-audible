import socket

import mediafile
import pytest
from beets import metadata_plugins
from beets.library import Item
from beets.test._common import DummyIO
from beets.util import cached_classproperty


def _no_network(*args, **kwargs):
    raise OSError("tests must not use the network")


# Patched here, not in a fixture, so that this also covers importing the plugin.
socket.getaddrinfo = _no_network
socket.socket.connect = _no_network

from .fake_audible import FakeAudible  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_beets_globals():
    """Let each test create its own plugin instance.

    Beets remembers plugin instances for the life of the process, and refuses to register a media field twice.
    """
    metadata_plugins.find_metadata_source_plugins.cache_clear()
    metadata_plugins.get_metadata_source.cache_clear()
    metadata_plugins.get_penalty.cache_clear()
    cached_classproperty.cache.clear()
    media_fields, item_fields = set(vars(mediafile.MediaFile)), set(Item._media_fields)
    yield
    for name in set(vars(mediafile.MediaFile)) - media_fields:
        delattr(mediafile.MediaFile, name)
    Item._media_fields.intersection_update(item_fields)


@pytest.fixture
def io(request, monkeypatch, capteesys):
    """Scripted keyboard input. Beets' helpers expect this fixture but don't ship it."""
    dummy = DummyIO(monkeypatch, capteesys)
    if request.instance:
        request.instance.io = dummy
    return dummy


@pytest.fixture
def audible(monkeypatch):
    fake = FakeAudible()
    monkeypatch.setattr("beetsplug.api.request.urlopen", fake.urlopen)
    monkeypatch.setattr("beetsplug.api.sleep", lambda seconds: None)
    yield fake
    # The plugin catches broad exceptions, so an unexpected request wouldn't fail the test by itself.
    assert not fake.unexpected
