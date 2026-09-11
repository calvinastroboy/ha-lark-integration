"""Webhook handler for Lark messages."""
from __future__ import annotations

import json
import logging
from typing import Any

from aiohttp import web

from homeassistant.components.webhook import async_register, async_unregister
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant

from .const import EVENT_LARK_BUTTON_CALLBACK, EVENT_LARK_COMMAND

_LOGGER = logging.getLogger(__name__)


async def async_setup_webhook(
    hass: HomeAssistant, entry: ConfigEntry, webhook_id: str
) -> None:
    """Set up webhook for Lark integration."""
    async_register(
        hass,
        entry.domain,
        "Lark Webhook",
        webhook_id,
        handle_webhook,
    )
    _LOGGER.info("Lark webhook registered: %s", webhook_id)


async def async_unload_webhook(hass: HomeAssistant, webhook_id: str) -> None:
    """Unload webhook for Lark integration."""
    async_unregister(hass, webhook_id)
    _LOGGER.info("Lark webhook unregistered: %s", webhook_id)


async def handle_webhook(
    hass: HomeAssistant, webhook_id: str, request: web.Request
) -> web.Response:
    """Handle incoming webhook from Lark."""
    try:
        data = await request.json()
        _LOGGER.debug("Received webhook data: %s", data)

        # Handle URL verification challenge (Lark requires this)
        if data.get("type") == "url_verification":
            challenge = data.get("challenge", "")
            return web.json_response({"challenge": challenge})

        # Event schema 2.0 (current Lark/Feishu format). The event type lives in
        # the header, e.g. "im.message.receive_v1" or "card.action.trigger".
        if data.get("schema") == "2.0":
            header = data.get("header", {})
            event_type = header.get("event_type")
            event = data.get("event", {})

            if event_type == "im.message.receive_v1":
                await _handle_message_event(hass, event)
            elif event_type in ("card.action.trigger", "im.card.action.trigger"):
                await _handle_card_action_event(hass, event)
            else:
                _LOGGER.debug("Unhandled v2 event type: %s", event_type)

            return web.json_response({"code": 0, "msg": "success"})

        # Legacy event schema v1 (kept for backward compatibility)
        if data.get("type") == "event_callback":
            event = data.get("event", {})
            event_type = event.get("type")

            if event_type == "message":
                await _handle_message_event(hass, event)
            elif event_type == "card_action":
                await _handle_card_action_event(hass, event)
            else:
                _LOGGER.debug("Unhandled event type: %s", event_type)

            return web.json_response({"success": True})

        # Unknown webhook type
        _LOGGER.warning("Unknown webhook payload type: %s", data.get("type"))
        return web.json_response({"success": False}, status=400)

    except json.JSONDecodeError:
        _LOGGER.error("Invalid JSON in webhook request")
        return web.json_response({"error": "Invalid JSON"}, status=400)
    except Exception as err:
        _LOGGER.error("Error handling webhook: %s", err)
        return web.json_response({"error": str(err)}, status=500)


async def _handle_message_event(hass: HomeAssistant, event: dict[str, Any]) -> None:
    """Handle incoming message event from Lark."""
    message = event.get("message", {})
    message_type = message.get("message_type")
    content_str = message.get("content", "{}")

    try:
        content = json.loads(content_str)
    except json.JSONDecodeError:
        content = {}

    # Extract message details
    sender_id = event.get("sender", {}).get("sender_id", {})
    chat_id = message.get("chat_id")
    message_id = message.get("message_id")

    # Fire event in Home Assistant
    event_data = {
        "message_type": message_type,
        "content": content,
        "text": content.get("text", ""),
        "sender_id": sender_id,
        "chat_id": chat_id,
        "message_id": message_id,
    }

    hass.bus.async_fire(EVENT_LARK_COMMAND, event_data)
    _LOGGER.info("Fired lark_command event: %s", event_data)


async def _handle_card_action_event(hass: HomeAssistant, event: dict[str, Any]) -> None:
    """Handle interactive card button callback from Lark."""
    action = event.get("action", {})
    value = action.get("value", {})

    # The button value may be a JSON string (v1) or already a dict (v2)
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            value = {}

    # Extract action details
    action_type = value.get("action")
    entity_id = value.get("entity_id")

    if not action_type or action_type == "dismiss":
        _LOGGER.debug("Dismiss action or no action specified")
        return

    # Fire button callback event
    event_data = {
        "action": action_type,
        "entity_id": entity_id,
        "sender_id": event.get("operator", {}).get("operator_id", {}),
        "message_id": event.get("context", {}).get("open_message_id"),
    }

    hass.bus.async_fire(EVENT_LARK_BUTTON_CALLBACK, event_data)
    _LOGGER.info("Fired lark_button_callback event: %s", event_data)

    # Automatically execute the action if it's a valid service call
    if action_type and entity_id:
        try:
            domain, service = action_type.rsplit(".", 1)
            await hass.services.async_call(
                domain,
                service,
                {"entity_id": entity_id},
                blocking=True,
            )
            _LOGGER.info("Executed action: %s on %s", action_type, entity_id)
        except ValueError:
            _LOGGER.error("Invalid action format: %s", action_type)
        except Exception as err:
            _LOGGER.error("Failed to execute action: %s", err)
