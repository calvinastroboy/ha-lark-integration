"""Constants for the Lark integration."""

DOMAIN = "lark"

# Configuration keys
CONF_APP_ID = "app_id"
CONF_APP_SECRET = "app_secret"
CONF_TARGETS = "targets"
CONF_WEBHOOK_ID = "webhook_id"

# Lark API endpoints
# Use larksuite.com for international; feishu.cn for China mainland
LARK_API_BASE_INTL = "https://open.larksuite.com/open-apis"
LARK_API_BASE_CN = "https://open.feishu.cn/open-apis"
LARK_API_BASE = LARK_API_BASE_INTL  # Default to international

CONF_API_REGION = "api_region"
REGION_INTERNATIONAL = "international"
REGION_CHINA = "china"
# URL paths (appended to base)
LARK_TOKEN_PATH = "/auth/v3/tenant_access_token/internal"
LARK_SEND_MESSAGE_PATH = "/im/v1/messages"
LARK_UPLOAD_IMAGE_PATH = "/im/v1/images"
LARK_LIST_CHATS_PATH = "/im/v1/chats"

# Token cache
TOKEN_EXPIRY = 7000  # 2 hours in seconds, use 7000 for safety margin

# Events
EVENT_LARK_COMMAND = "lark_command"
EVENT_LARK_BUTTON_CALLBACK = "lark_button_callback"

# Webhook
WEBHOOK_PATH = "/api/webhook/lark_bot"

# Message types
MSG_TYPE_TEXT = "text"
MSG_TYPE_IMAGE = "image"
MSG_TYPE_INTERACTIVE = "interactive"

# Target types
TARGET_TYPE_USER = "open_id"
TARGET_TYPE_CHAT = "chat_id"

# Services
SERVICE_SEND_MESSAGE = "send_message"
ATTR_MESSAGE = "message"
ATTR_TITLE = "title"
ATTR_TARGET = "target"
ATTR_TARGET_TYPE = "target_type"
ATTR_IMAGE_URL = "image_url"
ATTR_BUTTONS = "buttons"
