"""Lark API client wrapper."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import aiohttp

from .const import (
    LARK_API_BASE_CN,
    LARK_API_BASE_INTL,
    LARK_LIST_CHATS_PATH,
    LARK_SEND_MESSAGE_PATH,
    LARK_TOKEN_PATH,
    LARK_UPLOAD_IMAGE_PATH,
    REGION_CHINA,
    TOKEN_EXPIRY,
)

_LOGGER = logging.getLogger(__name__)


class LarkAPIClient:
    """Lark API client for communicating with Lark Open Platform."""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        session: aiohttp.ClientSession,
        region: str = "international",
    ):
        """Initialize the Lark API client."""
        self.app_id = app_id
        self.app_secret = app_secret
        self.session = session
        self.base_url = LARK_API_BASE_CN if region == REGION_CHINA else LARK_API_BASE_INTL
        self._token: str | None = None
        self._token_expiry: float = 0
        self._token_lock = asyncio.Lock()

    def _url(self, path: str) -> str:
        """Build full API URL."""
        return f"{self.base_url}{path}"

    async def _get_tenant_access_token(self) -> str:
        """Get tenant access token from Lark API."""
        async with self._token_lock:
            if self._token and time.time() < self._token_expiry:
                return self._token

            _LOGGER.debug("Requesting new tenant access token")
            try:
                async with self.session.post(
                    self._url(LARK_TOKEN_PATH),
                    json={"app_id": self.app_id, "app_secret": self.app_secret},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    response.raise_for_status()
                    data = await response.json()

                    if data.get("code") != 0:
                        raise Exception(f"Lark API error: {data.get('msg')}")

                    self._token = data["tenant_access_token"]
                    self._token_expiry = time.time() + TOKEN_EXPIRY
                    return self._token

            except Exception as err:
                _LOGGER.error("Failed to get tenant access token: %s", err)
                raise

    async def validate_credentials(self) -> bool:
        """Validate App ID and App Secret."""
        try:
            token = await self._get_tenant_access_token()
            return bool(token)
        except Exception:
            return False

    async def list_chats(self) -> list[dict[str, Any]]:
        """List all chats the bot is a member of."""
        token = await self._get_tenant_access_token()
        chats = []
        page_token = None

        try:
            while True:
                params: dict[str, Any] = {"page_size": 50}
                if page_token:
                    params["page_token"] = page_token

                async with self.session.get(
                    self._url(LARK_LIST_CHATS_PATH),
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    response.raise_for_status()
                    data = await response.json()

                    if data.get("code") != 0:
                        _LOGGER.error("Failed to list chats: %s", data.get("msg"))
                        break

                    items = data.get("data", {}).get("items", [])
                    for chat in items:
                        chats.append({
                            "chat_id": chat.get("chat_id"),
                            "name": chat.get("name", "Unnamed Chat"),
                            "description": chat.get("description", ""),
                            "owner_id": chat.get("owner_id", ""),
                        })

                    # Handle pagination
                    if data.get("data", {}).get("has_more"):
                        page_token = data["data"].get("page_token")
                    else:
                        break

            _LOGGER.debug("Found %d chats", len(chats))
            return chats

        except Exception as err:
            _LOGGER.error("Failed to list chats: %s", err)
            return chats

    async def send_text_message(
        self, receive_id: str, receive_id_type: str, text: str,
    ) -> bool:
        """Send a text message."""
        token = await self._get_tenant_access_token()

        try:
            async with self.session.post(
                self._url(LARK_SEND_MESSAGE_PATH),
                params={"receive_id_type": receive_id_type},
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "receive_id": receive_id,
                    "msg_type": "text",
                    "content": json.dumps({"text": text}),
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                if data.get("code") != 0:
                    _LOGGER.error("Failed to send message: %s", data.get("msg"))
                    return False
                return True

        except Exception as err:
            _LOGGER.error("Failed to send message: %s", err)
            return False

    async def send_post_message(
        self, receive_id: str, receive_id_type: str,
        title: str, content_lines: list[list[dict]],
    ) -> bool:
        """Send a rich text (post) message with title and structured content."""
        token = await self._get_tenant_access_token()

        post_content = {
            "zh_cn": {"title": title, "content": content_lines}
        }

        try:
            async with self.session.post(
                self._url(LARK_SEND_MESSAGE_PATH),
                params={"receive_id_type": receive_id_type},
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "receive_id": receive_id,
                    "msg_type": "post",
                    "content": json.dumps(post_content),
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                if data.get("code") != 0:
                    _LOGGER.error("Failed to send post: %s", data.get("msg"))
                    return False
                return True

        except Exception as err:
            _LOGGER.error("Failed to send post: %s", err)
            return False

    async def upload_image(self, image_data: bytes) -> str | None:
        """Upload an image to Lark and return the image key."""
        token = await self._get_tenant_access_token()

        try:
            form = aiohttp.FormData()
            form.add_field("image_type", "message")
            form.add_field("image", image_data, filename="image.jpg", content_type="image/jpeg")

            async with self.session.post(
                self._url(LARK_UPLOAD_IMAGE_PATH),
                headers={"Authorization": f"Bearer {token}"},
                data=form,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                if data.get("code") != 0:
                    _LOGGER.error("Failed to upload image: %s", data.get("msg"))
                    return None
                return data.get("data", {}).get("image_key")

        except Exception as err:
            _LOGGER.error("Failed to upload image: %s", err)
            return None

    async def send_image_message(
        self, receive_id: str, receive_id_type: str, image_key: str,
    ) -> bool:
        """Send an image message."""
        token = await self._get_tenant_access_token()

        try:
            async with self.session.post(
                self._url(LARK_SEND_MESSAGE_PATH),
                params={"receive_id_type": receive_id_type},
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "receive_id": receive_id,
                    "msg_type": "image",
                    "content": json.dumps({"image_key": image_key}),
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                if data.get("code") != 0:
                    _LOGGER.error("Failed to send image: %s", data.get("msg"))
                    return False
                return True

        except Exception as err:
            _LOGGER.error("Failed to send image: %s", err)
            return False

    async def send_interactive_card(
        self, receive_id: str, receive_id_type: str, card: dict[str, Any],
    ) -> bool:
        """Send an interactive card message."""
        token = await self._get_tenant_access_token()

        try:
            async with self.session.post(
                self._url(LARK_SEND_MESSAGE_PATH),
                params={"receive_id_type": receive_id_type},
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "receive_id": receive_id,
                    "msg_type": "interactive",
                    "content": json.dumps(card),
                },
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                if data.get("code") != 0:
                    _LOGGER.error("Failed to send card: %s", data.get("msg"))
                    return False
                return True

        except Exception as err:
            _LOGGER.error("Failed to send card: %s", err)
            return False

    async def download_image(self, url: str) -> bytes | None:
        """Download image from URL."""
        try:
            async with self.session.get(
                url, timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                return await response.read()
        except Exception as err:
            _LOGGER.error("Failed to download image from %s: %s", url, err)
            return None
