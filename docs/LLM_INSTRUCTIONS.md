# Instructions for LLM: Using the Chat Webhook API

You have access to a Chat Webhook API that connects to Claude Code. Use it to execute coding tasks, create files, and have multi-turn conversations.

## Quick Reference

| Action | Method | Endpoint |
|--------|--------|----------|
| Send message | POST | `/chat` |
| Check task status | GET | `/task/{task_id}` |
| Continue conversation | POST | `/task/{task_id}/continue` |
| List all tasks | GET | `/tasks` |

## Authentication

Include this header in ALL requests:
```
Authorization: Bearer YOUR_API_KEY
```

---

## How to Use

### Step 1: Send a Message

```http
POST /chat
Content-Type: application/json

{
  "message": "Create a Python script that calculates fibonacci numbers"
}
```

**Response options:**

A) **Immediate response** (simple messages):
```json
{"status": "success", "response": "..."}
```

B) **Async task** (complex tasks):
```json
{"status": "processing", "task_id": "abc-123"}
```

### Step 2: If Async, Poll for Status

```http
GET /task/abc-123
```

**Response:**
```json
{
  "status": "processing",
  "logs": [
    {"time": "14:30", "message": "🔧 Using tool: Write"},
    {"time": "14:31", "message": "💬 Creating fibonacci.py..."}
  ]
}
```

Keep polling until `status` becomes `completed` or `failed`.

### Step 3: Handle Completion

When `status` is `completed`:
```json
{
  "status": "completed",
  "response": "I've created fibonacci.py with the implementation...",
  "session_id": "sess-xyz"
}
```

### Step 4: Continue if Needed

If Claude asked a question or you want to give follow-up instructions:

```http
POST /task/abc-123/continue
Content-Type: application/json

{
  "message": "Also add a function for factorial"
}
```

Then poll `/task/abc-123` again for the result.

---

## Decision Tree

```
1. Send POST /chat with your message
   │
   ├─► status: "success" ──► Done! Use the response.
   │
   └─► status: "processing" ──► Got task_id
       │
       2. Poll GET /task/{task_id}
       │
       ├─► status: "processing" ──► Wait & poll again
       │
       ├─► status: "completed" ──► Done! Use the response.
       │   │
       │   └─► Need follow-up? ──► POST /task/{id}/continue
       │                           then go to step 2
       │
       └─► status: "failed" ──► Check error field, handle failure
```

---

## Example: Full Workflow

**You want to create a website:**

```
1. POST /chat
   {"message": "Create a landing page for my AI startup"}

   Response: {"status": "processing", "task_id": "task-001"}

2. GET /task/task-001

   Response: {
     "status": "completed",
     "response": "I have a few questions: What's your company name? What services do you offer?",
     "session_id": "sess-abc"
   }

3. POST /task/task-001/continue
   {"message": "Company: NeuralWorks. Services: AI consulting, ML model development, Data analysis"}

   Response: {"status": "processing", "task_id": "task-001"}

4. GET /task/task-001

   Response: {
     "status": "completed",
     "response": "I've created index.html with a modern landing page for NeuralWorks...",
     "logs": [
       {"message": "🔧 Using tool: Write"},
       {"message": "💬 Created index.html with hero section..."},
       {"message": "🔧 Using tool: Write"},
       {"message": "💬 Created styles.css..."}
     ]
   }
```

---

## Important Notes

1. **Poll interval**: Wait 2-5 seconds between status checks
2. **Logs show progress**: Use `logs` array to see what Claude is doing
3. **Session persists**: The `session_id` lets Claude remember previous context
4. **Files are created**: Claude can create/edit files in its workspace
5. **Timeout**: Tasks timeout after ~2 minutes of processing

---

## Error Handling

| HTTP Code | Meaning | Action |
|-----------|---------|--------|
| 401 | Invalid/missing API key | Check Authorization header |
| 404 | Task not found | Verify task_id is correct |
| 400 | Bad request | Check request body format |
| 500 | Server error | Retry or report issue |
