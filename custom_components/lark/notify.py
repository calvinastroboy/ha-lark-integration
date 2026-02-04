"""Lark notification platform."""
from __future__ import annotations

import json
import logging
from typing import Any

import aiohttp

from homeassistant.components.notify import (
    ATTR_DATA,
    ATTR_TARGET,
    ATTR_TITLE,
    BaseNotificationService,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .const import CONF_TARGETS, DOMAIN, TARGET_TYPE_CHAT, TARGET_TYPE_USER

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities,
) -> None:
    """Set up Lark notify from a config entry."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    api_client = entry_data["api_client"]
    config_data = entry_data["config"]
    default_targets = config_data.get(CONF_TARGETS, [])

    # Create and register the service
    service = LarkNotificationService(hass, api_client, default_targets)

    # Register as notify.lark service
    hass.services.async_register(
        "notify",
        "lark",
        service.async_send_message,
    )


class LarkNotificationService(BaseNotificationService):
    """Implement the notification service for Lark."""

    def __init__(self, hass: HomeAssistant, api_client, default_targets: list[str]):
        """Initialize the service."""
        self.hass = hass
        self.api_client = api_client
        self.default_targets = default_targets

    async def async_send_message(self, message: str = "", **kwargs: Any) -> None:
        """Send a message to Lark."""
        title = kwargs.get(ATTR_TITLE)
        data = kwargs.get(ATTR_DATA, {})
        targets = kwargs.get(ATTR_TARGET, self.default_targets)

        # Ensure targets is a list
        if isinstance(targets, str):
            targets = [targets]
        elif not targets:
            targets = self.default_targets

        if not targets:
            _LOGGER.warning("No targets specified for Lark notification")
            return

        # Extract data
        image_url = data.get("image_url")
        buttons = data.get("buttons", [])
        target_type = data.get("target_type", TARGET_TYPE_CHAT)

        # Determine message type
        if buttons:
            # Send interactive card
            await self._send_interactive_card(
                targets, title, message, image_url, buttons, target_type
            )
        elif image_url:
            # Send image with optional text
            await self._send_image_message(targets, message, image_url, target_type)
        else:
            # Send simple text message
            await self._send_text_message(targets, message, target_type)

    async def _send_text_message(
        self, targets: list[str], message: str, target_type: str
    ) -> None:
        """Send a simple text message."""
        receive_id_type = self._get_receive_id_type(target_type)

        for target in targets:
            success = await self.api_client.send_text_message(
                receive_id=target,
                receive_id_type=receive_id_type,
                text=message,
            )
            if not success:
                _LOGGER.error("Failed to send text message to %s", target)

    async def _send_image_message(
        self, targets: list[str], message: str, image_url: str, target_type: str
    ) -> None:
        """Send an image message with optional text."""
        # Download image
        image_data = await self._download_image(image_url)
        if not image_data:
            _LOGGER.error("Failed to download image from %s", image_url)
            return

        # Upload image to Lark
        image_key = await self.api_client.upload_image(image_data)
        if not image_key:
            _LOGGER.error("Failed to upload image to Lark")
            return

        receive_id_type = self._get_receive_id_type(target_type)

        # Send image message to each target
        for target in targets:
            # Send text message first if provided
            if message:
                await self.api_client.send_text_message(
                    receive_id=target,
                    receive_id_type=receive_id_type,
                    text=message,
                )

            # Send image
            success = await self.api_client.send_image_message(
                receive_id=target,
                receive_id_type=receive_id_type,
                image_key=image_key,
            )
            if not success:
                _LOGGER.error("Failed to send image message to %s", target)

    async def _send_interactive_card(
        self,
        targets: list[str],
        title: str | None,
        message: str,
        image_url: str | None,
        buttons: list[dict[str, Any]],
        target_type: str,
    ) -> None:
        """Send an interactive card with buttons."""
        # Build card JSON
        card = {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": "blue",
                "title": {"content": title or "Notification", "tag": "plain_text"},
            },
            "elements": [],
        }

        # Add message
        if message:
            card["elements"].append({
                "tag": "div",
                "text": {"content": message, "tag": "plain_text"},
            })

        # Add image if provided
        if image_url:
            # For cards, we need to upload the image first
            image_data = await self._download_image(image_url)
            if image_data:
                image_key = await self.api_client.upload_image(image_data)
                if image_key:
                    card["elements"].append({
                        "tag": "img",
                        "img_key": image_key,
                        "alt": {"tag": "plain_text", "content": "Image"},
                    })

        # Add buttons
        if buttons:
            actions = []
            for button in buttons:
                button_text = button.get("text", "Button")
                button_action = button.get("action")
                entity_id = button.get("entity_id")

                action_item = {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": button_text},
                    "type": "primary" if button_action != "dismiss" else "default",
                }

                # Store action data in button value (for webhook callback)
                if button_action and button_action != "dismiss":
                    action_item["value"] = json.dumps({
                        "action": button_action,
                        "entity_id": entity_id,
                    })

                actions.append(action_item)

            card["elements"].append({"tag": "action", "actions": actions})

        receive_id_type = self._get_receive_id_type(target_type)

        # Send card to each target
        for target in targets:
            success = await self.api_client.send_interactive_card(
                receive_id=target,
                receive_id_type=receive_id_type,
                card=card,
            )
            if not success:
                _LOGGER.error("Failed to send interactive card to %s", target)

    async def _download_image(self, image_url: str) -> bytes | None:
        """Download image from URL."""
        try:
            async with self.api_client.session.get(
                image_url, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                return await response.read()
        except aiohttp.ClientError as err:
            _LOGGER.error("Failed to download image: %s", err)
            return None
        except Exception as err:
            _LOGGER.error("Unexpected error downloading image: %s", err)
            return None

    def _get_receive_id_type(self, target_type: str) -> str:
        """Determine the receive_id_type based on target_type."""
        if target_type == TARGET_TYPE_USER:
            return "open_id"
        return "chat_id"
