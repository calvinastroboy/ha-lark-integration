"""Config flow for Lark integration."""
from __future__ import annotations

import logging
from typing import Any
import uuid

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_API_REGION,
    CONF_APP_ID,
    CONF_APP_SECRET,
    CONF_TARGETS,
    CONF_WEBHOOK_ID,
    DOMAIN,
    REGION_CHINA,
    REGION_INTERNATIONAL,
)
from .lark_api import LarkAPIClient

_LOGGER = logging.getLogger(__name__)

REGION_OPTIONS = {
    REGION_INTERNATIONAL: "Lark (International)",
    REGION_CHINA: "飛書 (中國大陸)",
}


class LarkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Lark."""

    VERSION = 1

    def __init__(self):
        """Initialize the config flow."""
        self.app_id: str | None = None
        self.app_secret: str | None = None
        self.region: str = REGION_INTERNATIONAL
        self.api_client: LarkAPIClient | None = None
        self.available_chats: list[dict[str, Any]] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step — credentials + region."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self.app_id = user_input[CONF_APP_ID]
            self.app_secret = user_input[CONF_APP_SECRET]
            self.region = user_input.get(CONF_API_REGION, REGION_INTERNATIONAL)

            # Check not already configured
            await self.async_set_unique_id(self.app_id)
            self._abort_if_unique_id_configured()

            # Validate credentials
            session = aiohttp_client.async_get_clientsession(self.hass)
            self.api_client = LarkAPIClient(
                self.app_id, self.app_secret, session, self.region
            )

            if await self.api_client.validate_credentials():
                return await self.async_step_select_targets()
            else:
                errors["base"] = "invalid_auth"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_APP_ID): str,
                vol.Required(CONF_APP_SECRET): str,
                vol.Required(CONF_API_REGION, default=REGION_INTERNATIONAL): vol.In(
                    REGION_OPTIONS
                ),
            }),
            errors=errors,
        )

    async def async_step_select_targets(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle target selection step."""
        errors: dict[str, str] = {}

        if not self.available_chats:
            self.available_chats = await self.api_client.list_chats()

        if user_input is not None:
            selected_targets = user_input.get(CONF_TARGETS, [])
            webhook_id = str(uuid.uuid4())

            return self.async_create_entry(
                title=f"Lark ({self.app_id[:8]}…)",
                data={
                    CONF_APP_ID: self.app_id,
                    CONF_APP_SECRET: self.app_secret,
                    CONF_API_REGION: self.region,
                    CONF_TARGETS: selected_targets,
                    CONF_WEBHOOK_ID: webhook_id,
                },
            )

        chat_options = {
            chat["chat_id"]: chat["name"]
            for chat in self.available_chats
        }

        if not chat_options:
            chat_options = {}

        return self.async_show_form(
            step_id="select_targets",
            data_schema=vol.Schema({
                vol.Optional(CONF_TARGETS, default=[]): cv.multi_select(chat_options),
            }),
            description_placeholders={
                "chat_count": str(len(chat_options)),
            },
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> LarkOptionsFlowHandler:
        """Get the options flow."""
        return LarkOptionsFlowHandler()


class LarkOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle Lark options."""

    def __init__(self) -> None:
        """Initialize options flow.

        ``config_entry`` is provided by the framework and must not be set here:
        since Home Assistant 2024.11 ``OptionsFlow.config_entry`` is a read-only
        property, so assigning it raises ``AttributeError`` and breaks the whole
        options flow.
        """
        self.available_chats: list[dict[str, Any]] = []

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        app_id = self.config_entry.data[CONF_APP_ID]
        app_secret = self.config_entry.data[CONF_APP_SECRET]
        region = self.config_entry.data.get(CONF_API_REGION, REGION_INTERNATIONAL)
        session = aiohttp_client.async_get_clientsession(self.hass)
        api_client = LarkAPIClient(app_id, app_secret, session, region)

        if not self.available_chats:
            self.available_chats = await api_client.list_chats()

        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_TARGETS: user_input.get(CONF_TARGETS, [])},
            )
            return self.async_create_entry(title="", data={})

        chat_options = {
            chat["chat_id"]: chat["name"]
            for chat in self.available_chats
        }
        current_targets = self.config_entry.data.get(CONF_TARGETS, [])

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_TARGETS, default=current_targets): cv.multi_select(chat_options),
            }),
        )
