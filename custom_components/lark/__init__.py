"""The Lark integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_BUTTONS,
    ATTR_IMAGE_URL,
    ATTR_MESSAGE,
    ATTR_TARGET,
    ATTR_TARGET_TYPE,
    ATTR_TITLE,
    CONF_API_REGION,
    CONF_APP_ID,
    CONF_APP_SECRET,
    CONF_WEBHOOK_ID,
    DOMAIN,
    REGION_INTERNATIONAL,
    SERVICE_SEND_MESSAGE,
    TARGET_TYPE_CHAT,
    TARGET_TYPE_USER,
)
from .lark_api import LarkAPIClient
from .webhook import async_setup_webhook, async_unload_webhook

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.NOTIFY]

SERVICE_SEND_MESSAGE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_TITLE): cv.string,
        vol.Optional(ATTR_TARGET): vol.Any(cv.string, cv.ensure_list),
        vol.Optional(ATTR_TARGET_TYPE, default=TARGET_TYPE_CHAT): vol.In(
            [TARGET_TYPE_CHAT, TARGET_TYPE_USER]
        ),
        vol.Optional(ATTR_IMAGE_URL): cv.string,
        vol.Optional(ATTR_BUTTONS): cv.ensure_list,
    }
)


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

    # Register the lark.send_message service so rich notifications (images,
    # interactive cards and explicit targets) can be sent. The generic
    # notify.send_message service only accepts message/title.
    _async_register_services(hass)

    # Reload the entry when its data/options change (e.g. default targets)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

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
        # Remove the service once the last entry is gone
        if not hass.data[DOMAIN] and hass.services.has_service(
            DOMAIN, SERVICE_SEND_MESSAGE
        ):
            hass.services.async_remove(DOMAIN, SERVICE_SEND_MESSAGE)

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    """Register the integration services (idempotent)."""
    if hass.services.has_service(DOMAIN, SERVICE_SEND_MESSAGE):
        return

    async def _async_handle_send_message(call: ServiceCall) -> None:
        """Handle the lark.send_message service call."""
        data: dict[str, Any] = {}
        for key in (ATTR_TARGET, ATTR_TARGET_TYPE, ATTR_IMAGE_URL, ATTR_BUTTONS):
            if key in call.data:
                data[key] = call.data[key]

        entities = [
            entry_data.get("entity")
            for entry_data in hass.data.get(DOMAIN, {}).values()
        ]
        entities = [entity for entity in entities if entity is not None]
        if not entities:
            _LOGGER.warning("No Lark notify entity is available")
            return

        for entity in entities:
            await entity.async_send_message(
                call.data[ATTR_MESSAGE],
                call.data.get(ATTR_TITLE),
                data=data,
            )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        _async_handle_send_message,
        schema=SERVICE_SEND_MESSAGE_SCHEMA,
    )
