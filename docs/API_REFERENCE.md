# Chat Webhook API Reference

This API provides access to Claude Code for executing tasks, creating files, and having multi-turn conversations.

## Base URL

```
http://localhost:8000
```

## Authentication

All endpoints (except health check) require an API key via Bearer token:

```
Authorization: Bearer YOUR_API_KEY
```

---

## Endpoints

### 1. Health Check

Check if the API is running.

**Request:**
```
GET /
```

**Response:**
```json
{
  "status": "ok",
  "service": "chat-listener"
}
```

---

### 2. Send Message

Send a message to Claude Code. Simple messages return immediately; complex tasks run asynchronously.

**Request:**
```
POST /chat
Content-Type: application/json
Authorization: Bearer YOUR_API_KEY
```

**Body:**
```json
{
  "message": "your message here",
  "system_prompt": "optional system instructions",
  "callback_url": "optional webhook URL for async completion notification",
  "force_async": false
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `message` | string | Yes | The task or question for Claude |
| `system_prompt` | string | No | Custom instructions for Claude |
| `callback_url` | string | No | URL to POST results when async task completes |
| `force_async` | boolean | No | Force async processing even for simple messages |

**Response (Simple message - synchronous):**
```json
{
  "status": "success",
  "response": "Claude's response here",
  "message_type": "simple"
}
```

**Response (Complex task - asynchronous):**
```json
{
  "status": "processing",
  "task_id": "uuid-of-task",
  "message_type": "complex"
}
```

**Message Classification:**
- **Simple**: Greetings (hi, hello, thanks), short messages (<50 chars), basic questions
- **Complex**: Messages containing keywords like "build", "create", "implement", "code", "fix", "analyze", "write", "debug", "deploy", "test"

---

### 3. Get Task Status

Check the status of an async task and view logs.

**Request:**
```
GET /task/{task_id}
Authorization: Bearer YOUR_API_KEY
```

**Response:**
```json
{
  "task_id": "uuid-of-task",
  "status": "processing",
  "response": null,
  "error": null,
  "session_id": "claude-session-id",
  "logs": [
    {
      "time": "14:30:45",
      "message": "🔧 Using tool: Write"
    },
    {
      "time": "14:30:46",
      "message": "💬 Creating the file now..."
    }
  ],
  "created_at": "2024-01-15T14:30:00.000000"
}
```

| Field | Description |
|-------|-------------|
| `status` | One of: `queued`, `processing`, `completed`, `failed` |
| `response` | Claude's final response (when completed) |
| `error` | Error message (when failed) |
| `session_id` | Claude session ID for continuing conversation |
| `logs` | Array of recent activity logs with timestamps |

**Log message prefixes:**
- `🔧 Using tool: X` - Claude is using a tool (Read, Write, Edit, Bash, etc.)
- `💬 text` - Claude's thinking/response text
- `📝 User: text` - User's continuation message

---

### 4. Continue Conversation

Continue a conversation after Claude asked a question or you want to provide follow-up instructions.

**Request:**
```
POST /task/{task_id}/continue
Content-Type: application/json
Authorization: Bearer YOUR_API_KEY
```

**Body:**
```json
{
  "message": "your follow-up response"
}
```

**Response:**
```json
{
  "status": "processing",
  "task_id": "uuid-of-task",
  "message": "Continuing conversation..."
}
```

After this, poll `GET /task/{task_id}` to get the updated response.

---

### 5. List All Tasks

Get a list of all tasks (useful for debugging).

**Request:**
```
GET /tasks
Authorization: Bearer YOUR_API_KEY
```

**Response:**
```json
{
  "tasks": [
    {
      "task_id": "uuid-1",
      "status": "completed",
      "created_at": "2024-01-15T14:30:00.000000"
    },
    {
      "task_id": "uuid-2",
      "status": "processing",
      "created_at": "2024-01-15T14:35:00.000000"
    }
  ]
}
```

---

## Usage Patterns

### Pattern 1: Simple Question (Synchronous)

```bash
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "What is Python?"}'
```

Response is immediate.

### Pattern 2: Complex Task (Asynchronous)

**Step 1: Start task**
```bash
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "Create a React todo app with TypeScript"}'
```

**Step 2: Poll for completion**
```bash
curl http://localhost:8000/task/{task_id} \
  -H "Authorization: Bearer YOUR_API_KEY"
```

Repeat until `status` is `completed` or `failed`.

### Pattern 3: Multi-Turn Conversation

**Step 1: Start task**
```bash
curl -X POST http://localhost:8000/chat \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "Create a website for my business"}'
```

**Step 2: Check status - Claude may ask questions**
```bash
curl http://localhost:8000/task/{task_id} \
  -H "Authorization: Bearer YOUR_API_KEY"
```

Response might include Claude asking: "What type of business? What pages do you need?"

**Step 3: Continue with your answer**
```bash
curl -X POST http://localhost:8000/task/{task_id}/continue \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "Its an AI consulting business. I need Home, Services, About, and Contact pages."}'
```

**Step 4: Poll again for completion**
```bash
curl http://localhost:8000/task/{task_id} \
  -H "Authorization: Bearer YOUR_API_KEY"
```

---

## Error Responses

**401 Unauthorized:**
```json
{
  "detail": "Missing API key"
}
```
or
```json
{
  "detail": "Invalid API key"
}
```

**404 Not Found:**
```json
{
  "detail": "Task not found"
}
```

**400 Bad Request:**
```json
{
  "detail": "message is required"
}
```

---

## Webhook Callbacks

If you provide a `callback_url` when starting a task, the API will POST the result when complete:

**Callback payload (success):**
```json
{
  "task_id": "uuid-of-task",
  "status": "completed",
  "response": "Claude's final response"
}
```

**Callback payload (failure):**
```json
{
  "task_id": "uuid-of-task",
  "status": "failed",
  "error": "Error message"
}
```

---

## Tips for LLM Integration

1. **Always check task status** - Complex tasks run asynchronously. Poll `/task/{id}` until `status` is `completed`.

2. **Use logs for progress** - The `logs` array shows what Claude is doing in real-time. Useful for long-running tasks.

3. **Handle conversations** - If Claude's response indicates it needs more information, use `/task/{id}/continue` to provide it.

4. **Session continuity** - The `session_id` in task responses allows Claude to remember context across multiple turns.

5. **Workspace awareness** - Claude operates in a configured workspace directory. Files created will be in that directory.

6. **Timeout handling** - Very long tasks may timeout. Check for error responses and handle appropriately.
