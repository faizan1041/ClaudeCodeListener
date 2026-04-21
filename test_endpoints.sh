#!/bin/bash
# Test script for Chat Webhook API
# Usage: ./test_endpoints.sh

set -e

# Load environment variables
source .env

BASE_URL="http://localhost:8000"
AUTH_HEADER="Authorization: Bearer $CHAT_API_KEY"

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "========================================"
echo "Chat Webhook API Test Suite"
echo "========================================"
echo ""

# Test 1: Health check
echo -e "${YELLOW}Test 1: Health Check${NC}"
response=$(curl -s "$BASE_URL/")
echo "Response: $response"
if echo "$response" | grep -q '"status":"ok"'; then
    echo -e "${GREEN}✓ PASSED${NC}"
else
    echo -e "${RED}✗ FAILED${NC}"
fi
echo ""

# Test 2: Auth rejection (no API key)
echo -e "${YELLOW}Test 2: Auth Rejection (no key)${NC}"
response=$(curl -s -w "\n%{http_code}" "$BASE_URL/chat" -X POST \
    -H "Content-Type: application/json" \
    -d '{"message":"hello"}')
http_code=$(echo "$response" | tail -n1)
body=$(echo "$response" | sed '$d')
echo "HTTP Code: $http_code"
echo "Response: $body"
if [ "$http_code" = "401" ]; then
    echo -e "${GREEN}✓ PASSED${NC}"
else
    echo -e "${RED}✗ FAILED (expected 401)${NC}"
fi
echo ""

# Test 3: Simple message (sync response)
echo -e "${YELLOW}Test 3: Simple Message (sync)${NC}"
response=$(curl -s "$BASE_URL/chat" -X POST \
    -H "$AUTH_HEADER" \
    -H "Content-Type: application/json" \
    -d '{"message":"hello"}')
echo "Response: $response"
if echo "$response" | grep -q '"status":"success"'; then
    echo -e "${GREEN}✓ PASSED${NC}"
else
    echo -e "${RED}✗ FAILED${NC}"
fi
echo ""

# Test 4: Complex message (async response)
echo -e "${YELLOW}Test 4: Complex Message (async)${NC}"
response=$(curl -s "$BASE_URL/chat" -X POST \
    -H "$AUTH_HEADER" \
    -H "Content-Type: application/json" \
    -d '{"message":"create a simple hello world html file"}')
echo "Response: $response"
if echo "$response" | grep -q '"status":"processing"'; then
    echo -e "${GREEN}✓ PASSED${NC}"
    # Extract task_id
    TASK_ID=$(echo "$response" | grep -o '"task_id":"[^"]*"' | cut -d'"' -f4)
    echo "Task ID: $TASK_ID"
else
    echo -e "${RED}✗ FAILED${NC}"
    exit 1
fi
echo ""

# Test 5: Check task status (with logs)
echo -e "${YELLOW}Test 5: Check Task Status${NC}"
echo "Waiting for task to process..."
sleep 5

for i in {1..12}; do
    response=$(curl -s "$BASE_URL/task/$TASK_ID" -H "$AUTH_HEADER")
    status=$(echo "$response" | grep -o '"status":"[^"]*"' | cut -d'"' -f4)

    echo "[$i] Status: $status"

    # Show logs if any
    logs=$(echo "$response" | python3 -c "import sys, json; d=json.load(sys.stdin); logs=d.get('logs',[]); print('\n'.join([l['message'][:80] for l in logs[-5:]]))" 2>/dev/null || echo "")
    if [ -n "$logs" ]; then
        echo "Recent logs:"
        echo "$logs"
    fi

    if [ "$status" = "completed" ] || [ "$status" = "failed" ]; then
        break
    fi

    sleep 5
done

echo ""
echo "Final response:"
echo "$response" | python3 -c "import sys, json; d=json.load(sys.stdin); print(json.dumps(d, indent=2))" 2>/dev/null || echo "$response"

if echo "$response" | grep -q '"status":"completed"'; then
    echo -e "${GREEN}✓ PASSED${NC}"

    # Check if session_id is present
    if echo "$response" | grep -q '"session_id"'; then
        SESSION_ID=$(echo "$response" | grep -o '"session_id":"[^"]*"' | cut -d'"' -f4)
        echo "Session ID: $SESSION_ID"
    fi
else
    echo -e "${RED}✗ FAILED${NC}"
fi
echo ""

# Test 6: Continue task (if session exists)
if [ -n "$SESSION_ID" ] && [ "$SESSION_ID" != "null" ]; then
    echo -e "${YELLOW}Test 6: Continue Task${NC}"
    response=$(curl -s "$BASE_URL/task/$TASK_ID/continue" -X POST \
        -H "$AUTH_HEADER" \
        -H "Content-Type: application/json" \
        -d '{"message":"add a blue background color"}')
    echo "Response: $response"
    if echo "$response" | grep -q '"status":"processing"'; then
        echo -e "${GREEN}✓ PASSED${NC}"

        echo "Waiting for continuation..."
        sleep 10

        response=$(curl -s "$BASE_URL/task/$TASK_ID" -H "$AUTH_HEADER")
        echo "Final status:"
        echo "$response" | python3 -c "import sys, json; d=json.load(sys.stdin); print(json.dumps({'status': d['status'], 'response': d.get('response','')[:200]}, indent=2))" 2>/dev/null || echo "$response"
    else
        echo -e "${RED}✗ FAILED${NC}"
    fi
    echo ""
else
    echo -e "${YELLOW}Test 6: Continue Task - SKIPPED (no session_id)${NC}"
    echo ""
fi

# Test 7: List all tasks
echo -e "${YELLOW}Test 7: List Tasks${NC}"
response=$(curl -s "$BASE_URL/tasks" -H "$AUTH_HEADER")
echo "Response: $response" | python3 -c "import sys, json; d=json.load(sys.stdin); print(json.dumps(d, indent=2))" 2>/dev/null || echo "$response"
if echo "$response" | grep -q '"tasks"'; then
    echo -e "${GREEN}✓ PASSED${NC}"
else
    echo -e "${RED}✗ FAILED${NC}"
fi
echo ""

# Check workspace for created files
echo -e "${YELLOW}Checking workspace for created files:${NC}"
WORKSPACE="${CLAUDE_WORKSPACE:-$(pwd)}"
echo "Workspace: $WORKSPACE"
ls -la "$WORKSPACE" 2>/dev/null | head -10 || echo "Could not list workspace"
echo ""

echo "========================================"
echo "Test Suite Complete"
echo "========================================"
