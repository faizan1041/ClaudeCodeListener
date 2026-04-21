# Message Listener

## Purpose

Listen for incoming messages from WhatsApp, Slack, or any chat channel, send them to an LLM, and respond back to the user.

## Inputs

- `message`: The incoming message text from the user
- `source`: The platform (slack, whatsapp, generic)
- `provider`: LLM provider (anthropic, openai, google) - defaults to anthropic
- `system_prompt`: Optional custom system prompt for the LLM

## Process

### Step 1: Receive Webhook

The API listens on these endpoints:

| Endpoint | Platform | Format |
|----------|----------|--------|
| `POST /webhook/slack` | Slack Events API | JSON |
| `POST /webhook/whatsapp` | WhatsApp (Meta or Twilio) | JSON or form-data |
| `POST /webhook/generic` | Any platform | JSON |
| `POST /chat` | Direct API calls | JSON |

### Step 2: Extract Message

Parse the incoming payload to extract:
- Message text
- Sender information
- Channel/conversation ID
- Thread ID (for threaded replies)

### Step 3: Get LLM Response

Call `llm_service.get_llm_response()` with the message. Supports:
- Anthropic Claude (default)
- OpenAI GPT-4
- Google Gemini

### Step 4: Send Response

Reply to the original platform:
- **Slack**: Post to channel via `chat.postMessage` API
- **WhatsApp Meta**: Send via Graph API
- **WhatsApp Twilio**: Return TwiML response
- **Generic**: Return JSON response

## Output

```json
{
  "status": "success",
  "response": "The LLM's response text",
  "sender": "user_id or phone number"
}
```

## Error Handling

- If message is empty: Return `{"status": "ignored", "reason": "empty message"}`
- If bot message (Slack): Ignore to prevent loops
- If unknown payload format: Return `{"status": "error", "reason": "..."}`
- If LLM API fails: Exception is raised, should be caught and logged

## Environment Variables

Required in `.env`:

```bash
# LLM Providers (at least one)
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
GOOGLE_API_KEY=...

# Slack (if using Slack)
SLACK_BOT_TOKEN=xoxb-...

# WhatsApp Meta (if using Meta Business API)
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_ACCESS_TOKEN=...

# Webhook verification
WEBHOOK_VERIFY_TOKEN=your_verify_token
```

## Execution Scripts

- `execution/chat_webhook.py` - Main webhook API
- `execution/llm_service.py` - LLM interaction logic

## Deployment

**Local development:**
```bash
cd execution
python chat_webhook.py
# API runs at http://localhost:8000
```

**Modal deployment:**
```bash
modal deploy execution/chat_webhook.py
# Returns public URL like https://xxx.modal.run
```

**Modal dev server:**
```bash
modal serve execution/chat_webhook.py
# Hot-reloading dev server
```

## API Reference

### POST /chat (Direct Chat)

Simple endpoint for direct LLM interaction:

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Hello, how are you?"}'
```

Response:
```json
{
  "status": "success",
  "response": "I'm doing well, thank you for asking! How can I help you today?"
}
```

### POST /webhook/slack

Configure in Slack App settings:
1. Enable Events API
2. Set Request URL to `https://your-url/webhook/slack`
3. Subscribe to `message.channels`, `message.im` events

### POST /webhook/whatsapp

**For Meta Business API:**
1. Set webhook URL to `https://your-url/webhook/whatsapp`
2. Set verify token to match `WEBHOOK_VERIFY_TOKEN`
3. Subscribe to `messages` webhook field

**For Twilio:**
1. Set "When a message comes in" URL to `https://your-url/webhook/whatsapp`

## Notes

- Slack bot messages are automatically ignored to prevent infinite loops
- WhatsApp requires business verification for production use
- The generic endpoint tries common field names: `message`, `text`, `content`, `body`
- All responses include the original sender for tracking
