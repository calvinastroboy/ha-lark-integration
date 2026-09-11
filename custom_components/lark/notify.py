"""Lark notification entity platform."""
from __future__ import annotations

import json
import logging
from typing import Any

import aiohttp

from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_TARGETS, DOMAIN, TARGET_TYPE_CHAT, TARGET_TYPE_USER

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Lark notify entity from a config entry."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    api_client = entry_data["api_client"]
    config_data = entry_data["config"]
    default_targets = config_data.get(CONF_TARGETS, [])

    entity = LarkNotifyEntity(entry, api_client, default_targets)
    entry_data["entity"] = entity
    async_add_entities([entity])


class LarkNotifyEntity(NotifyEntity):
    """Lark notification entity."""

    _attr_has_entity_name = True
    _attr_name = "Lark"
    _attr_supported_features = NotifyEntityFeature.TITLE

    def __init__(self, entry: ConfigEntry, api_client, default_targets: list[str]):
        """Initialize the entity."""
        self._entry = entry
        self.api_client = api_client
        self.default_targets = default_targets
        self._attr_unique_id = f"{entry.entry_id}_notify"

    async def async_send_message(self, message: str, title: str | None = None, **kwargs: Any) -> None:
        """Send a message via Lark."""
        data = kwargs.get("data", {}) or {}
        targets = data.get("target", self.default_targets)

        # Ensure targets is a list
        if isinstance(targets, str):
            targets = [targets]
        elif not targets:
            targets = self.default_targets

        if not targets:
            _LOGGER.warning("No targets specified for Lark notification")
            return

        image_url = data.get("image_url")
        buttons = data.get("buttons", [])
        target_type = data.get("target_type", TARGET_TYPE_CHAT)

        if buttons:
            await self._send_interactive_card(
                targets, title, message, image_url, buttons, target_type
            )
        elif image_url:
            await self._send_image_with_text(targets, title, message, image_url, target_type)
        elif title:
            await self._send_post_message(targets, title, message, target_type)
        else:
            await self._send_text_message(targets, message, target_type)

    async def _send_text_message(
        self, targets: list[str], message: str, target_type: str
    ) -> None:
        """Send a simple text message."""
        receive_id_type = self._get_receive_id_type(target_type)
        for target in targets:
            success = await self.api_client.send_text_message(
                receive_id=target, receive_id_type=receive_id_type, text=message,
            )
            if not success:
                _LOGGER.error("Failed to send text to %s", target)

    async def _send_post_message(
        self, targets: list[str], title: str, message: str, target_type: str
    ) -> None:
        """Send a rich text (post) message with title."""
        receive_id_type = self._get_receive_id_type(target_type)
        content_lines = [[{"tag": "text", "text": message}]]

        for target in targets:
            success = await self.api_client.send_post_message(
                receive_id=target, receive_id_type=receive_id_type,
                title=title, content_lines=content_lines,
            )
            if not success:
                _LOGGER.error("Failed to send post to %s", target)

    async def _send_image_with_text(
        self, targets: list[str], title: str | None, message: str,
        image_url: str, target_type: str,
    ) -> None:
        """Send image + text as a rich post message."""
        image_data = await self.api_client.download_image(image_url)
        if not image_data:
            _LOGGER.error("Failed to download image from %s, sending text only", image_url)
            await self._send_text_message(targets, message, target_type)
            return

        image_key = await self.api_client.upload_image(image_data)
        if not image_key:
            _LOGGER.error("Failed to upload image to Lark, sending text only")
            await self._send_text_message(targets, message, target_type)
            return

        receive_id_type = self._get_receive_id_type(target_type)
        content_lines = [
            [{"tag": "text", "text": message}],
            [{"tag": "img", "image_key": image_key}],
        ]

        for target in targets:
            success = await self.api_client.send_post_message(
                receive_id=target, receive_id_type=receive_id_type,
                title=title or "", content_lines=content_lines,
            )
            if not success:
                _LOGGER.error("Failed to send image post to %s", target)

    async def _send_interactive_card(
        self, targets: list[str], title: str | None, message: str,
        image_url: str | None, buttons: list[dict[str, Any]], target_type: str,
    ) -> None:
        """Send an interactive card with buttons."""
        card = {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": "blue",
                "title": {"content": title or "Notification", "tag": "plain_text"},
            },
            "elements": [],
        }

        if message:
            card["elements"].append({
                "tag": "div",
                "text": {"content": message, "tag": "plain_text"},
            })

        if image_url:
            image_data = await self.api_client.download_image(image_url)
            if image_data:
                image_key = await self.api_client.upload_image(image_data)
                if image_key:
                    card["elements"].append({
                        "tag": "img",
                        "img_key": image_key,
                        "alt": {"tag": "plain_text", "content": "Image"},
                    })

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

                if button_action and button_action != "dismiss":
                    action_item["value"] = json.dumps({
                        "action": button_action,
                        "entity_id": entity_id,
                    })

                actions.append(action_item)

            card["elements"].append({"tag": "action", "actions": actions})

        receive_id_type = self._get_receive_id_type(target_type)

        for target in targets:
            success = await self.api_client.send_interactive_card(
                receive_id=target, receive_id_type=receive_id_type, card=card,
            )
            if not success:
                _LOGGER.error("Failed to send card to %s", target)

    def _get_receive_id_type(self, target_type: str) -> str:
        """Determine the receive_id_type."""
        if target_type == TARGET_TYPE_USER:
            return "open_id"
        return "chat_id"
