# OpenClaw + Claude Code Architecture

## Overview Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              YOUR NETWORK                                    │
└─────────────────────────────────────────────────────────────────────────────┘

   ┌───────────────────┐                      ┌────────────────────────────────┐
   │   RASPBERRY PI    │                      │      DEVELOPMENT MACHINE       │
   │   (Open Claw)     │                      │      (Your MacBook/PC)         │
   │                   │                      │                                │
   │  ┌─────────────┐  │    HTTP Request      │  ┌──────────────────────────┐  │
   │  │  SuperNova  │  │ ──────────────────►  │  │   Chat Webhook API       │  │
   │  │   Agent     │  │                      │  │   (localhost:8000)       │  │
   │  │             │  │                      │  │                          │  │
   │  │  "Create a  │  │  POST /chat          │  │  ┌────────────────────┐  │  │
   │  │   website"  │  │  {message: "..."}    │  │  │  Message Router    │  │  │
   │  └─────────────┘  │                      │  │  │                    │  │  │
   │                   │                      │  │  │  Simple ─► Sync    │  │  │
   │                   │                      │  │  │  Complex ─► Async  │  │  │
   │                   │                      │  │  └────────┬───────────┘  │  │
   │                   │                      │  │           │              │  │
   │                   │                      │  │           ▼              │  │
   │                   │                      │  │  ┌────────────────────┐  │  │
   │                   │                      │  │  │   Claude Code CLI  │  │  │
   │                   │                      │  │  │   (Pro Account)    │  │  │
   │                   │                      │  │  └────────┬───────────┘  │  │
   │                   │                      │  │           │              │  │
   │                   │                      │  └───────────┼──────────────┘  │
   │                   │                      │              │                 │
   │                   │                      │              ▼                 │
   │                   │                      │  ┌──────────────────────────┐  │
   │                   │     JSON Response    │  │    ISOLATED WORKSPACE    │  │
   │  ┌─────────────┐  │ ◄──────────────────  │  │    /openclaw-workspace   │  │
   │  │   Result    │  │                      │  │                          │  │
   │  │             │  │  {status, response,  │  │  📁 Projects created     │  │
   │  │  "Website   │  │   logs, session_id}  │  │  📄 Files written        │  │
   │  │   created!" │  │                      │  │  🔒 Separate from your   │  │
   │  └─────────────┘  │                      │  │     personal projects    │  │
   │                   │                      │  └──────────────────────────┘  │
   └───────────────────┘                      └────────────────────────────────┘

        🔓 Limited Access                              🔐 Full Access
        (Only API endpoint)                         (Your projects safe)
```

## Request Flow

```
┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
│          │     │          │     │          │     │          │     │          │
│  User    │────►│  Open    │────►│  Chat    │────►│  Claude  │────►│ Workspace│
│  Voice/  │     │  Claw    │     │  Webhook │     │  Code    │     │  Files   │
│  Text    │     │  (Pi)    │     │  API     │     │  CLI     │     │  Created │
│          │     │          │     │          │     │          │     │          │
└──────────┘     └──────────┘     └──────────┘     └──────────┘     └──────────┘
                      │                │                │
                      │                │                │
                      ▼                ▼                ▼
                 ┌─────────┐     ┌─────────┐     ┌─────────┐
                 │ Parse   │     │ Auth &  │     │ Execute │
                 │ Command │     │ Route   │     │ Tasks   │
                 └─────────┘     └─────────┘     └─────────┘
```

## Security Model

```
┌─────────────────────────────────────────────────────────────────┐
│                     SECURITY BOUNDARIES                          │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│   Raspberry Pi (Open Claw)                                       │
│   ┌─────────────────────────────┐                               │
│   │ ✗ No access to your code    │                               │
│   │ ✗ No access to your files   │                               │
│   │ ✗ No direct Claude access   │                               │
│   │ ✓ Only knows API endpoint   │                               │
│   │ ✓ Only sends text messages  │                               │
│   └─────────────────────────────┘                               │
│                    │                                             │
│                    │ API Key Required                            │
│                    ▼                                             │
│   Chat Webhook API (Your Machine)                                │
│   ┌─────────────────────────────┐                               │
│   │ ✓ Validates all requests    │                               │
│   │ ✓ Isolated workspace only   │                               │
│   │ ✓ Claude Code Pro account   │                               │
│   │ ✓ Full audit logs           │                               │
│   └─────────────────────────────┘                               │
│                    │                                             │
│                    │ Workspace Boundary                          │
│                    ▼                                             │
│   ┌─────────────────────────────┐   ┌─────────────────────────┐ │
│   │   /openclaw-workspace       │   │  /your-projects         │ │
│   │   (Open Claw can access)    │   │  (Protected - No access)│ │
│   │                             │   │                         │ │
│   │   📁 Generated projects     │   │  📁 Client work         │ │
│   │   📄 Created files          │   │  📁 Personal projects   │ │
│   └─────────────────────────────┘   │  📁 Sensitive data      │ │
│                                     └─────────────────────────┘ │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Conversation Flow (Multi-Turn)

```
┌─────────┐          ┌─────────┐          ┌─────────┐
│  Open   │          │   API   │          │ Claude  │
│  Claw   │          │         │          │  Code   │
└────┬────┘          └────┬────┘          └────┬────┘
     │                    │                    │
     │  POST /chat        │                    │
     │  "Create website"  │                    │
     │───────────────────►│                    │
     │                    │  Execute prompt    │
     │                    │───────────────────►│
     │                    │                    │
     │                    │  "What kind of     │
     │                    │   website?"        │
     │                    │◄───────────────────│
     │  {task_id,         │                    │
     │   session_id,      │                    │
     │   response: "?"}   │                    │
     │◄───────────────────│                    │
     │                    │                    │
     │  POST /continue    │                    │
     │  "AI consulting"   │                    │
     │───────────────────►│                    │
     │                    │  Resume session    │
     │                    │───────────────────►│
     │                    │                    │
     │                    │  Creates files     │
     │                    │◄───────────────────│
     │  {response:        │                    │
     │   "Done!"}         │                    │
     │◄───────────────────│                    │
     │                    │                    │
     ▼                    ▼                    ▼
```

## Components Summary

| Component | Location | Purpose |
|-----------|----------|---------|
| **Open Claw** | Raspberry Pi | Voice/text interface for users |
| **Chat Webhook API** | Your Machine | Secure bridge to Claude Code |
| **Claude Code CLI** | Your Machine | Executes tasks (Pro subscription) |
| **Isolated Workspace** | Your Machine | Safe sandbox for generated files |
| **Your Projects** | Your Machine | Protected from external access |

## Key Benefits

1. **Security**: Raspberry Pi never touches your actual projects
2. **Isolation**: All generated work goes to a dedicated workspace
3. **Pro Features**: Uses your Claude Code Pro subscription
4. **Multi-Turn**: Supports conversations with follow-up questions
5. **Audit Trail**: Full logging of all requests and actions
