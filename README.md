# OpenClaw Listener

A secure webhook API that bridges external devices (like Raspberry Pi running OpenClaw) to Claude Code, enabling AI-powered task execution without exposing your personal projects.

## Why This Exists

```
┌───────────────────┐                      ┌────────────────────────────────┐
│   RASPBERRY PI    │                      │      YOUR MACHINE              │
│   (OpenClaw)      │     HTTP API         │                                │
│                   │ ──────────────────►  │  Chat Webhook API → Claude Code│
│   "Create a       │                      │           ↓                    │
│    website"       │ ◄──────────────────  │  Isolated Workspace            │
│                   │     Response         │  (Your projects stay safe)     │
└───────────────────┘                      └────────────────────────────────┘
```

**Problem:** You want to use Claude Code from external devices, but don't want those devices to have access to your personal/client projects.

**Solution:** This API acts as a secure bridge. External devices only communicate via HTTP - they never touch your filesystem. Claude Code operates in an isolated workspace.

## Features

- **Secure API Access** - API key authentication on all endpoints
- **Smart Routing** - Simple messages return instantly; complex tasks run async
- **Live Progress Logs** - See what Claude is doing in real-time
- **Multi-Turn Conversations** - Continue conversations when Claude asks questions
- **Isolated Workspace** - All generated files stay in a dedicated directory
- **Pro Subscription Support** - Uses your Claude Code Pro account via OAuth token

## Quick Start

### 1. Clone & Setup

```bash
git clone https://github.com/faizan1041/DOEOpenClawListener.git
cd DOEOpenClawListener

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install fastapi uvicorn httpx python-dotenv
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Edit `.env`:

```bash
# Required
CHAT_API_KEY=your-secret-api-key          # Any random string for auth
CLAUDE_WORKSPACE=/path/to/workspace        # Isolated directory for Claude
CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-...   # From: claude setup-token

# Optional
OPENAI_API_KEY=...
SLACK_BOT_TOKEN=...
```

### 3. Get Claude OAuth Token

```bash
claude setup-token
```

This creates a long-lived token for API access. Copy the token to your `.env` file.

### 4. Start the Server

```bash
source venv/bin/activate
source .env
python execution/chat_webhook.py
```

Server runs at `http://0.0.0.0:8000`

### 5. Test It

```bash
# Health check
curl http://localhost:8000/

# Send a message
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer your-secret-api-key" \
  -H "Content-Type: application/json" \
  -d '{"message": "What is Python?"}'
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check |
| POST | `/chat` | Send a message to Claude |
| GET | `/task/{id}` | Check task status & logs |
| POST | `/task/{id}/continue` | Continue a conversation |
| GET | `/tasks` | List all tasks |

See [API Reference](docs/API_REFERENCE.md) for full documentation.

## Usage Examples

### Simple Question (Instant Response)

```bash
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer $CHAT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "hello"}'

# Response:
# {"status": "success", "response": "Hello! How can I help you?", "message_type": "simple"}
```

### Complex Task (Async)

```bash
# Start task
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer $CHAT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "Create a React todo app"}'

# Response:
# {"status": "processing", "task_id": "abc-123", "message_type": "complex"}

# Check progress
curl http://localhost:8000/task/abc-123 \
  -H "Authorization: Bearer $CHAT_API_KEY"

# Response includes logs:
# {
#   "status": "processing",
#   "logs": [
#     {"time": "14:30", "message": "🔧 Using tool: Write"},
#     {"time": "14:31", "message": "💬 Creating App.tsx..."}
#   ]
# }
```

### Multi-Turn Conversation

```bash
# Claude asks a question
curl http://localhost:8000/task/abc-123 -H "Authorization: Bearer $CHAT_API_KEY"
# {"response": "What styling framework do you prefer?", "session_id": "sess-xyz"}

# Continue the conversation
curl -X POST http://localhost:8000/task/abc-123/continue \
  -H "Authorization: Bearer $CHAT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "Use Tailwind CSS"}'
```

## Project Structure

```
DOEOpenClawListener/
├── execution/
│   ├── chat_webhook.py    # Main API server
│   └── llm_service.py     # Claude Code integration
├── docs/
│   ├── API_REFERENCE.md   # Full API documentation
│   ├── LLM_INSTRUCTIONS.md # Instructions for other LLMs
│   └── ARCHITECTURE_DIAGRAM.md
├── .env.example           # Environment template
├── test_endpoints.sh      # Test script
└── README.md
```

## Security Model

```
Raspberry Pi (OpenClaw)        Your Machine
┌─────────────────────┐       ┌─────────────────────────────┐
│ ✗ No file access    │       │ ┌─────────────────────────┐ │
│ ✗ No code access    │ ───►  │ │ Chat Webhook API        │ │
│ ✓ Only HTTP API     │       │ │ (validates all requests)│ │
└─────────────────────┘       │ └───────────┬─────────────┘ │
                              │             ▼               │
                              │ ┌─────────────────────────┐ │
                              │ │ Isolated Workspace      │ │
                              │ │ /openclaw-workspace     │ │
                              │ └─────────────────────────┘ │
                              │                             │
                              │ ┌─────────────────────────┐ │
                              │ │ Your Projects (SAFE)    │ │
                              │ │ /clients, /personal     │ │
                              │ └─────────────────────────┘ │
                              └─────────────────────────────┘
```

## Running Tests

```bash
chmod +x test_endpoints.sh
./test_endpoints.sh
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `CHAT_API_KEY` | Yes | API key for authentication |
| `CLAUDE_WORKSPACE` | Yes | Isolated workspace directory |
| `CLAUDE_CODE_OAUTH_TOKEN` | Yes | From `claude setup-token` |
| `SLACK_BOT_TOKEN` | No | For Slack integration |
| `WHATSAPP_ACCESS_TOKEN` | No | For WhatsApp integration |

## Network Access

The server binds to `0.0.0.0:8000`, making it accessible from other devices on your network.

Find your local IP:
```bash
ifconfig | grep "inet " | grep -v 127.0.0.1
```

Access from other devices: `http://<your-ip>:8000`

## Documentation

- [API Reference](docs/API_REFERENCE.md) - Full endpoint documentation
- [LLM Instructions](docs/LLM_INSTRUCTIONS.md) - Guide for other LLMs to use this API
- [Architecture Diagram](docs/ARCHITECTURE_DIAGRAM.md) - Visual system overview

## License

MIT
