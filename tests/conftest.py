"""Shared fixtures."""

from unittest.mock import patch

import pytest

from .fake_weather import make_payload


@pytest.fixture(autouse=True)
def _custom(request):
    if "entry" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture(autouse=True)
def _frontend(request):
    """The real frontend is not needed to test the integration."""
    from unittest.mock import AsyncMock, Mock

    if "entry" not in request.fixturenames:
        yield
        return
    hass = request.getfixturevalue("hass")
    hass.config.components.update({"frontend", "http", "panel_custom"})
    hass.http = Mock(async_register_static_paths=AsyncMock())
    with patch("custom_components.thirsty_garden.add_extra_js_url"):
        yield


@pytest.fixture
def payload():
    return make_payload
