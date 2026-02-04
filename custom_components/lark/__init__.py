"""The Lark integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client

from .const import CONF_API_REGION, CONF_APP_ID, CONF_APP_SECRET, CONF_WEBHOOK_ID, DOMAIN, REGION_INTERNATIONAL
from .lark_api import LarkAPIClient
from .webhook import async_setup_webhook, async_unload_webhook

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.NOTIFY]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Lark from a config entry."""
    app_id = entry.data[CONF_APP_ID]
    app_secret = entry.data[CONF_APP_SECRET]
    region = entry.data.get(CONF_API_REGION, REGION_INTERNATIONAL)
    webhook_id = entry.data.get(CONF_WEBHOOK_ID)

    # Create API client
    session = aiohttp_client.async_get_clientsession(hass)
    api_client = LarkAPIClient(app_id, app_secret, session, region)

    # Validate credentials
    if not await api_client.validate_credentials():
        _LOGGER.error("Failed to validate Lark credentials")
        return False

    # Store API client in hass.data
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api_client": api_client,
        "config": entry.data,
    }

    # Set up webhook if webhook_id exists
    if webhook_id:
        await async_setup_webhook(hass, entry, webhook_id)

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _LOGGER.info("Lark integration setup completed")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    webhook_id = entry.data.get(CONF_WEBHOOK_ID)

    # Unload webhook
    if webhook_id:
        await async_unload_webhook(hass, webhook_id)

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
