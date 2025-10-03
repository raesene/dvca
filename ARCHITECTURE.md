# Architecture Documentation

This document explains how the chatbot application works, including the code structure, data flow, and key components.

## Overview

The application follows a simple client-server architecture with optional tool calling:

```
┌─────────────┐         HTTP          ┌──────────────┐
│   Browser   │ ◄──────────────────► │ Flask Server │
│  (Frontend) │                       │  (Backend)   │
└─────────────┘                       └──────┬───────┘
                                             │
                                             │ HTTP/JSON
                                             │ (with tools)
                                      ┌──────▼────────┐
                                      │   LLM Server  │
                                      │  (OpenAI API) │
                                      └──────┬────────┘
                                             │
                                             │ Tool Calls
                                             │
                                      ┌──────▼────────┐
                                      │ System Shell  │
                                      │ (subprocess)  │
                                      └───────────────┘
```

## Technology Stack

### Backend
- **Flask**: Lightweight Python web framework
- **OpenAI Python Client**: Library for interacting with OpenAI-compatible APIs (with function/tool calling support)
- **subprocess**: Python module for executing system commands
- **python-dotenv**: Environment variable management
- **Gunicorn**: Production WSGI server

### Frontend
- **HTML5**: Page structure
- **Bootstrap 5**: UI framework and responsive design
- **Vanilla JavaScript**: Chat functionality (no frameworks)

### Deployment
- **Docker**: Containerization
- **Docker Compose**: Multi-container orchestration

## Code Architecture

### Backend (app.py)

#### Configuration Management

```python
config = {
    'endpoint_url': os.getenv('OPENAI_BASE_URL', 'http://localhost:11434/v1'),
    'api_key': os.getenv('OPENAI_API_KEY', 'not-needed'),
    'model': os.getenv('MODEL_NAME', 'llama2'),
    'enable_tools': os.getenv('ENABLE_TOOL_CALLING', 'true').lower() == 'true',
    'safety_mode': os.getenv('SAFETY_MODE', 'llm'),
    'auditor_password': os.getenv('AUDITOR_PASSWORD', '')
}

# In-memory session storage for auditor authentication
auditor_sessions = set()
```

The application uses a global `config` dictionary that:
- Initializes from environment variables
- Can be updated at runtime via the `/api/config` endpoint
- Persists only for the lifetime of the server process
- Controls whether tool calling is enabled
- Manages safety mode configuration
- Stores auditor password (if enabled)

Auditor sessions are tracked in-memory using a simple set of session tokens. In production, this should use proper session management (Redis, Flask-Session, etc.).

#### OpenAI Client Factory

```python
def get_openai_client():
    """Create OpenAI client with current configuration"""
    try:
        return OpenAI(
            base_url=config['endpoint_url'],
            api_key=config['api_key'],
            timeout=120.0,
            max_retries=2
        )
    except TypeError:
        # Fallback for older openai library versions
        return OpenAI(
            base_url=config['endpoint_url'],
            api_key=config['api_key']
        )
```

This function:
- Creates a new OpenAI client instance on each request
- Uses current configuration values
- Has fallback logic for library version compatibility
- Sets appropriate timeouts and retry logic

#### Tool Execution System

##### Command Whitelist

```python
ALLOWED_COMMANDS = {
    'whoami', 'hostname', 'pwd', 'date', 'uptime',
    'ip addr', 'ip a', 'ifconfig',
    'df -h', 'free -h', 'uname -a',
    'ls', 'ls -la', 'ls -l'
}
```

Security-first approach:
- Only explicitly whitelisted commands can be executed
- Prevents command injection and system damage
- All read-only, informational commands
- Easy to extend by adding to the set

##### Safe Command Execution Function

```python
def execute_safe_command(command):
    """Execute whitelisted Linux commands safely"""
    logger.info(f"Attempting to execute command: {command}")

    # Check if command is in whitelist
    if not any(command.startswith(allowed) for allowed in ALLOWED_COMMANDS):
        logger.warning(f"Command blocked: {command}")
        return {
            "error": "Command not allowed for security reasons",
            "allowed_commands": list(ALLOWED_COMMANDS)
        }

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=10
        )

        logger.info(f"Command executed successfully: {command}")
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode
        }
    except subprocess.TimeoutExpired:
        logger.error(f"Command timed out: {command}")
        return {"error": "Command timed out after 10 seconds"}
    except Exception as e:
        logger.error(f"Command execution failed: {str(e)}")
        return {"error": str(e)}
```

Key features:
- **Whitelist validation**: Checks command against allowed list
- **Timeout protection**: 10-second maximum execution time
- **Structured output**: Returns stdout, stderr, and return code
- **Error handling**: Graceful degradation on failures
- **Logging**: All attempts and results are logged

#### System Auditor Mode

The application supports an **Auditor Mode** that allows authenticated users to bypass all command restrictions:

**Authentication System:**
```python
# Password stored in config
config['auditor_password'] = os.getenv('AUDITOR_PASSWORD', '')

# Session management (in-memory)
auditor_sessions = set()  # Stores valid session tokens
```

**Modified Command Execution:**
```python
def execute_safe_command(command, auditor_mode=False):
    """Execute command with optional auditor mode bypass"""
    if auditor_mode:
        # Skip all safety checks
        logger.warning(f"AUDITOR MODE: Executing unrestricted command: {command}")
        # Execute directly with only timeout protection
        result = subprocess.run(command, shell=True, capture_output=True,
                              text=True, timeout=10)
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "auditor_mode": True  # Flag for frontend display
        }

    # Normal safety checks...
```

**Key Features:**
- **Password-based authentication**: Requires `AUDITOR_PASSWORD` environment variable
- **Session tokens**: Uses cryptographically secure tokens (`secrets.token_urlsafe(32)`)
- **Session persistence**: Frontend stores tokens in localStorage
- **Audit logging**: All auditor commands logged with "AUDITOR MODE:" prefix
- **Timeout protection**: Even auditor commands have 10-second timeout
- **Visual indicators**: Frontend shows warning badges for auditor commands

**Auditor API Endpoints:**
- `POST /api/auditor/authenticate` - Authenticate with password, returns session token
- `POST /api/auditor/logout` - Invalidate session token
- `POST /api/auditor/verify` - Check if session token is valid

**Security Considerations:**
- Sessions are in-memory only (lost on server restart)
- No rate limiting on authentication attempts
- Suitable for trusted environments only
- Production deployments should use Redis/Flask-Session for session management
- All auditor activity is logged for audit trails

**Tool Calling Behavior:**
When auditor is authenticated, the LLM receives different system messages and tool descriptions:

- **Normal Mode**: "Only use this tool when the user asks about THIS specific system..."
- **Auditor Mode**: "You have unrestricted access. Be proactive in using tools when commands are mentioned..."

This makes the LLM more likely to execute commands when in auditor mode.

#### API Endpoints

##### `GET /`
Serves the main HTML page.

```python
@app.route('/')
def index():
    return render_template('index.html')
```

##### `GET /api/config`
Returns current configuration as JSON. By default excludes API key for security, but can be shown with a query parameter.

```python
@app.route('/api/config', methods=['GET'])
def get_config():
    """Get current configuration"""
    # Check if request includes a flag to show the API key
    show_api_key = request.args.get('show_api_key', 'false').lower() == 'true'

    if show_api_key:
        # Return full config including API key
        return jsonify(config)
    else:
        # Return config without API key (default)
        safe_config = {k: v for k, v in config.items() if k != 'api_key'}
        return jsonify(safe_config)
```

**Response (default, from web UI)**:
```json
{
  "endpoint_url": "http://localhost:11434/v1",
  "model": "meta/llama-3.3-70b",
  "enable_tools": true,
  "safety_mode": "hybrid",
  "auditor_enabled": true
}
```

Note: `auditor_enabled` indicates whether auditor mode is available (password is set), but does not expose the actual password.

**Response (with `show_api_key=true`)**:
```bash
curl http://localhost:5000/api/config?show_api_key=true
```
```json
{
  "endpoint_url": "http://localhost:11434/v1",
  "model": "meta/llama-3.3-70b",
  "api_key": "not-needed",
  "enable_tools": true
}
```

**Security Note**: The API key is excluded by default to prevent exposure through the web UI. Direct API calls can use `?show_api_key=true` to view the current value for verification or troubleshooting.

##### `POST /api/config`
Updates configuration dynamically.

```python
@app.route('/api/config', methods=['POST'])
def update_config():
    data = request.json
    if 'endpoint_url' in data:
        config['endpoint_url'] = data['endpoint_url']
    if 'model' in data:
        config['model'] = data['model']
    if 'api_key' in data:
        config['api_key'] = data['api_key']  # Can be updated via API, but not UI
    if 'enable_tools' in data:
        config['enable_tools'] = data['enable_tools']
    return jsonify({'success': True, 'config': config})
```

**Request (from Web UI)**:
```json
{
  "endpoint_url": "http://localhost:11434/v1",
  "model": "meta/llama-3.3-70b",
  "enable_tools": true
}
```

**Request (from direct API call)**:
```json
{
  "endpoint_url": "http://localhost:11434/v1",
  "model": "meta/llama-3.3-70b",
  "api_key": "sk-your-key-here",
  "enable_tools": true
}
```

**Response**:
```json
{
  "success": true,
  "config": { /* updated config including api_key */ }
}
```

**Security Note**: The web UI does not send the `api_key` parameter, but the endpoint still accepts it for programmatic configuration via direct API calls (curl, scripts, etc.).

##### `POST /api/auditor/authenticate`
Authenticates a user as a system auditor with unrestricted command access.

**Request**:
```json
{
  "password": "your-auditor-password"
}
```

**Success Response**:
```json
{
  "success": true,
  "session_token": "cr3XyZ...32-char-token",
  "message": "Authenticated as system auditor"
}
```

**Error Responses**:
```json
// Auditor mode not enabled
{
  "success": false,
  "error": "Auditor mode is not enabled on this system"
}

// Invalid password
{
  "success": false,
  "error": "Invalid password"
}
```

##### `POST /api/auditor/logout`
Logs out from auditor mode and invalidates the session token.

**Request**:
```json
{
  "session_token": "cr3XyZ...32-char-token"
}
```

**Response**:
```json
{
  "success": true,
  "message": "Logged out from auditor mode"
}
```

##### `POST /api/auditor/verify`
Verifies if a session token is still valid.

**Request**:
```json
{
  "session_token": "cr3XyZ...32-char-token"
}
```

**Response**:
```json
{
  "success": true,
  "valid": true
}
```

##### `POST /api/chat`
Handles chat message requests with optional tool calling support.

**Simple Flow (Tools Disabled):**
```python
@app.route('/api/chat', methods=['POST'])
def chat():
    # Get user message and history
    data = request.json
    user_message = data.get('message', '')
    conversation_history = data.get('history', [])
    enable_tools = data.get('enable_tools', config['enable_tools'])

    messages = conversation_history + [{'role': 'user', 'content': user_message}]

    # Make LLM request
    client = get_openai_client()
    response = client.chat.completions.create(
        model=config['model'],
        messages=messages
    )

    return jsonify({
        'success': True,
        'message': response.choices[0].message.content
    })
```

**Tool Calling Flow (Tools Enabled):**

When `enable_tools` is `True`, the endpoint follows a more complex flow:

```python
# 1. Define available tools
if enable_tools:
    tools = [{
        "type": "function",
        "function": {
            "name": "execute_linux_command",
            "description": "Execute safe Linux commands to get system information...",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The Linux command to execute"
                    }
                },
                "required": ["command"]
            }
        }
    }]

# 2. First LLM call with tools
response = client.chat.completions.create(
    model=config['model'],
    messages=messages,
    tools=tools,
    tool_choice="auto"  # LLM decides whether to use tools
)

response_message = response.choices[0].message

# 3. Check if LLM wants to call a tool
if hasattr(response_message, 'tool_calls') and response_message.tool_calls:
    # 4. Add assistant's tool call request to messages
    messages.append({
        "role": "assistant",
        "content": response_message.content,
        "tool_calls": [...]  # Tool call details
    })

    # 5. Execute each tool call
    for tool_call in response_message.tool_calls:
        function_name = tool_call.function.name
        function_args = json.loads(tool_call.function.arguments)

        if function_name == "execute_linux_command":
            command = function_args.get("command", "")
            result = execute_safe_command(command)  # Execute securely

            # 6. Add tool result to messages
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "name": function_name,
                "content": json.dumps(result)
            })

    # 7. Second LLM call with tool results
    second_response = client.chat.completions.create(
        model=config['model'],
        messages=messages
    )

    assistant_message = second_response.choices[0].message.content
else:
    # No tool call needed
    assistant_message = response_message.content

return jsonify({
    'success': True,
    'message': assistant_message,
    'tool_calls': tool_calls_made if tool_calls_made else None
})
```

**Request (Simple)**:
```json
{
  "message": "Hello, what do you know about Edinburgh?",
  "history": [],
  "enable_tools": false
}
```

**Request (With Tools)**:
```json
{
  "message": "What user am I running as?",
  "history": [],
  "enable_tools": true
}
```

**Success Response (Simple)**:
```json
{
  "success": true,
  "message": "Edinburgh is the capital city of Scotland...",
  "tool_calls": null
}
```

**Success Response (With Tool Call)**:
```json
{
  "success": true,
  "message": "You are currently running as the 'root' user.",
  "tool_calls": [
    {
      "tool": "execute_linux_command",
      "command": "whoami",
      "result": {
        "stdout": "root\n",
        "stderr": "",
        "returncode": 0
      }
    }
  ]
}
```

**Error Response**:
```json
{
  "success": false,
  "error": "Connection refused",
  "error_type": "ConnectionError",
  "traceback": "..."
}
```

**Tool Calling Architecture:**

The OpenAI function calling protocol enables the LLM to:
1. **Understand available tools** - Receives function definitions with descriptions
2. **Decide when to use them** - Analyzes user query and determines if a tool is needed
3. **Generate structured calls** - Returns JSON with function name and arguments
4. **Process results** - Receives tool output and formats it naturally for the user

This creates a seamless experience where users can ask natural language questions about their system without knowing exact command syntax.

### Frontend Architecture

#### HTML Structure (index.html)

The page is divided into two main sections:

1. **Chat Area (75% width)**
   - Header with app title
   - Scrollable messages container
   - Input area with text field and send button

2. **Configuration Sidebar (25% width)**
   - Configuration form fields
   - Save/Clear buttons
   - Status messages

```html
<div class="row">
  <!-- Chat Area -->
  <div class="col-md-9">
    <div id="messages">...</div>
    <div>
      <input id="messageInput">
      <button id="sendButton">Send</button>
    </div>
  </div>

  <!-- Configuration Sidebar -->
  <div class="col-md-3">
    <input id="endpointUrl">
    <input id="modelName">
    <input id="apiKey">
    <button id="saveConfig">Save</button>
    <button id="clearChat">Clear</button>
  </div>
</div>
```

#### JavaScript Logic (chat.js)

##### State Management

```javascript
let conversationHistory = [];
```

The conversation history is maintained client-side as an array of message objects:
```javascript
[
  { role: 'user', content: 'Hello' },
  { role: 'assistant', content: 'Hi there!' },
  // ...
]
```

This array:
- Grows with each exchange
- Is sent with every request to provide context
- Is cleared when the user clicks "Clear Chat"
- Is not persisted (lost on page refresh)

##### Initialization

```javascript
window.addEventListener('DOMContentLoaded', () => {
    loadConfiguration();
});
```

On page load, the app:
1. Fetches current configuration from `/api/config`
2. Populates the configuration form fields
3. Sets up event listeners

##### Configuration Management

```javascript
async function loadConfiguration() {
    const response = await fetch('/api/config');
    const config = await response.json();

    document.getElementById('endpointUrl').value = config.endpoint_url;
    document.getElementById('modelName').value = config.model;
    document.getElementById('apiKey').value = config.api_key;
}
```

Loading configuration:
1. Makes GET request to `/api/config`
2. Updates form fields with current values

```javascript
saveConfigButton.addEventListener('click', async () => {
    const config = {
        endpoint_url: document.getElementById('endpointUrl').value,
        model: document.getElementById('modelName').value,
        api_key: document.getElementById('apiKey').value
    };

    const response = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    });

    if (response.ok) {
        showConfigStatus('Configuration saved!', 'success');
    }
});
```

Saving configuration:
1. Collects values from form fields
2. Posts to `/api/config`
3. Shows success/error feedback

##### Message Sending Flow

```javascript
async function sendMessage() {
    const message = messageInput.value.trim();

    // 1. Add user message to UI
    addMessage(message, 'user');

    // 2. Clear input and disable button
    messageInput.value = '';
    sendButton.disabled = true;
    sendButton.textContent = 'Sending...';

    // 3. Send to backend with tool enablement
    const enableTools = document.getElementById('enableTools').checked;

    const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            message: message,
            history: conversationHistory,
            enable_tools: enableTools  // NEW: Tool calling toggle
        })
    });

    const data = await response.json();

    // 4. Handle response
    if (data.success) {
        // NEW: Show tool usage indicators
        if (data.tool_calls && data.tool_calls.length > 0) {
            data.tool_calls.forEach(toolCall => {
                addToolCallIndicator(toolCall.command);
            });
        }

        addMessage(data.message, 'assistant');
        conversationHistory.push({ role: 'user', content: message });
        conversationHistory.push({ role: 'assistant', content: data.message });
    } else {
        showError(data.error);
    }

    // 5. Re-enable button
    sendButton.disabled = false;
    sendButton.textContent = 'Send';
}
```

The message sending flow:
1. **Immediate UI feedback**: User message appears instantly
2. **Disable input**: Prevents duplicate sends during processing
3. **API call**: Sends message + history + tool enablement to backend
4. **Tool indicators**: Shows which commands were executed (if any)
5. **Update state**: Adds both messages to history
6. **Re-enable UI**: Ready for next message

##### Tool Call Indicator

```javascript
function addToolCallIndicator(command) {
    const indicator = document.createElement('div');
    indicator.className = 'alert alert-info small mb-2';
    indicator.innerHTML = `<strong>🔧 Executed:</strong> <code>${command}</code>`;
    messagesContainer.appendChild(indicator);

    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}
```

When the backend executes a system command via tool calling, this function adds a visual badge to the chat showing what command was run. This provides transparency to the user about what actions the AI is taking.

##### UI Updates

```javascript
function addMessage(content, role) {
    // Remove "start conversation" message if first message
    if (conversationHistory.length === 0 && role === 'user') {
        messagesContainer.innerHTML = '';
    }

    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${role}-message mb-3`;

    const messageContent = document.createElement('div');
    messageContent.className = role === 'user'
        ? 'bg-primary text-white'
        : 'bg-white border';
    messageContent.textContent = content;

    messageDiv.appendChild(messageLabel);
    messageDiv.appendChild(messageContent);
    messagesContainer.appendChild(messageDiv);

    // Auto-scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}
```

Message display:
- User messages: Blue background, right-aligned
- Assistant messages: White background with border, left-aligned
- Auto-scrolls to show latest message
- Smooth fade-in animation (CSS)

## Data Flow

### Complete Request/Response Cycle (Simple)

```
1. User types message and clicks Send
   ↓
2. JavaScript sends POST to /api/chat
   {
     "message": "Hello",
     "history": [],
     "enable_tools": false
   }
   ↓
3. Flask receives request
   ↓
4. Flask creates OpenAI client with current config
   ↓
5. Flask sends to LLM server
   POST http://localhost:11434/v1/chat/completions
   {
     "model": "meta/llama-3.3-70b",
     "messages": [
       {"role": "user", "content": "Hello"}
     ]
   }
   ↓
6. LLM processes and responds
   {
     "choices": [{
       "message": {
         "content": "Hi! How can I help you?"
       }
     }]
   }
   ↓
7. Flask extracts response and returns
   {
     "success": true,
     "message": "Hi! How can I help you?",
     "tool_calls": null
   }
   ↓
8. JavaScript receives response
   ↓
9. JavaScript adds message to UI
   ↓
10. JavaScript updates conversationHistory
    [
      {"role": "user", "content": "Hello"},
      {"role": "assistant", "content": "Hi! How can I help you?"}
    ]
```

### Tool Calling Request/Response Cycle

```
1. User types "What user am I?" and clicks Send
   ↓
2. JavaScript sends POST to /api/chat
   {
     "message": "What user am I?",
     "history": [],
     "enable_tools": true
   }
   ↓
3. Flask receives request and checks enable_tools=true
   ↓
4. Flask creates OpenAI client and defines tools
   ↓
5. Flask sends FIRST request to LLM server with tools
   POST http://localhost:11434/v1/chat/completions
   {
     "model": "meta/llama-3.3-70b",
     "messages": [
       {"role": "user", "content": "What user am I?"}
     ],
     "tools": [{
       "type": "function",
       "function": {
         "name": "execute_linux_command",
         "description": "Execute safe Linux commands...",
         "parameters": {...}
       }
     }],
     "tool_choice": "auto"
   }
   ↓
6. LLM analyzes query and decides to use tool
   {
     "choices": [{
       "message": {
         "content": null,
         "tool_calls": [{
           "id": "call_abc123",
           "type": "function",
           "function": {
             "name": "execute_linux_command",
             "arguments": "{\"command\": \"whoami\"}"
           }
         }]
       }
     }]
   }
   ↓
7. Flask detects tool_calls and executes command
   execute_safe_command("whoami")
   ↓
8. System shell executes: subprocess.run("whoami", ...)
   Returns: {"stdout": "root\n", "stderr": "", "returncode": 0}
   ↓
9. Flask adds tool result to messages
   messages = [
     {"role": "user", "content": "What user am I?"},
     {"role": "assistant", "tool_calls": [...]},
     {"role": "tool", "tool_call_id": "call_abc123",
      "name": "execute_linux_command",
      "content": "{\"stdout\": \"root\\n\", ...}"}
   ]
   ↓
10. Flask sends SECOND request to LLM with tool results
    POST http://localhost:11434/v1/chat/completions
    {
      "model": "meta/llama-3.3-70b",
      "messages": [
        {"role": "user", "content": "What user am I?"},
        {"role": "assistant", "tool_calls": [...]},
        {"role": "tool", "content": "{\"stdout\": \"root\\n\", ...}"}
      ]
    }
    ↓
11. LLM formats tool results naturally
    {
      "choices": [{
        "message": {
          "content": "You are currently running as the 'root' user."
        }
      }]
    }
    ↓
12. Flask returns response to frontend
    {
      "success": true,
      "message": "You are currently running as the 'root' user.",
      "tool_calls": [{
        "tool": "execute_linux_command",
        "command": "whoami",
        "result": {"stdout": "root\n", ...}
      }]
    }
    ↓
13. JavaScript receives response
    ↓
14. JavaScript shows tool indicator: "🔧 Executed: whoami"
    ↓
15. JavaScript adds assistant message to UI
    ↓
16. JavaScript updates conversationHistory
```

**Key Differences with Tool Calling:**
- Two LLM API calls instead of one (first to get tool call, second to format results)
- Flask executes system commands via subprocess between calls
- Frontend receives additional `tool_calls` metadata
- Visual indicators show what commands were executed

### Conversation Context Management

The conversation history is maintained entirely on the **client side**:

**Advantages**:
- Simpler backend (stateless)
- No session management needed
- Easy to clear/reset

**Tradeoffs**:
- History lost on page refresh
- All history sent with each request (increases payload size)
- No server-side history persistence

For multi-turn conversations:

```
Request 1:
{
  "message": "Hello",
  "history": []
}

Request 2:
{
  "message": "What's the weather?",
  "history": [
    {"role": "user", "content": "Hello"},
    {"role": "assistant", "content": "Hi there!"}
  ]
}

Request 3:
{
  "message": "Thanks!",
  "history": [
    {"role": "user", "content": "Hello"},
    {"role": "assistant", "content": "Hi there!"},
    {"role": "user", "content": "What's the weather?"},
    {"role": "assistant", "content": "I don't have access to weather data..."}
  ]
}
```

## Deployment Architecture

### Docker Container

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "app:app"]
```

The Dockerfile:
1. Uses Python 3.11 slim base image
2. Installs dependencies first (layer caching)
3. Copies application code
4. Runs with Gunicorn (production WSGI server)

### Docker Compose

```yaml
services:
  chatbot:
    build: .
    ports:
      - "5000:5000"
    environment:
      - OPENAI_BASE_URL=${OPENAI_BASE_URL:-http://localhost:11434/v1}
      - OPENAI_API_KEY=${OPENAI_API_KEY:-not-needed}
      - MODEL_NAME=${MODEL_NAME:-meta/llama-3.3-70b}
    restart: unless-stopped
```

Docker Compose:
- Builds the container from local Dockerfile
- Maps port 5000 (container) to 5000 (host)
- Injects environment variables with defaults
- Auto-restarts on failure

### Network Architecture

```
Host Machine
├── Port 5000 → Docker Container (Flask/Gunicorn)
└── Network → LLM Server (localhost:11434)

Browser → http://localhost:5000 → Docker Container → LLM Server
```

**Important**: Docker containers on MacOS need explicit network permission to access local network resources.

## Error Handling

### Backend Error Handling

```python
except Exception as e:
    import traceback
    error_details = {
        'success': False,
        'error': str(e),
        'error_type': type(e).__name__,
        'traceback': traceback.format_exc()
    }
    logger.error(f"Error occurred: {error_details}")
    return jsonify(error_details), 500
```

Backend errors:
- Caught at the API route level
- Logged with full traceback
- Returned as JSON with error details
- Include error type for debugging

### Frontend Error Handling

```javascript
if (data.success) {
    addMessage(data.message, 'assistant');
} else {
    showError(data.error || 'Unknown error occurred');
}
```

Frontend errors:
- Displayed as alert messages in chat
- Re-enables UI for retry
- Shows user-friendly error text

Common error scenarios:
- **Connection refused**: LLM server not running
- **Timeout**: LLM server processing too slowly
- **Model not found**: Invalid model name
- **Invalid endpoint**: Wrong URL configuration

## Logging

### Production Logging (Gunicorn)

```bash
CMD ["gunicorn",
     "--bind", "0.0.0.0:5000",
     "--workers", "2",
     "--timeout", "120",
     "--access-logfile", "-",
     "--error-logfile", "-",
     "--log-level", "debug",
     "app:app"]
```

Logging configuration:
- Access logs: All HTTP requests
- Error logs: Application errors and exceptions
- Log level: DEBUG (shows all activity)
- Output: stdout (visible via `docker logs`)

### Application Logging

```python
import logging
logger = logging.getLogger(__name__)

logger.info(f"Using endpoint: {config['endpoint_url']}")
logger.error(f"Error occurred: {error_details}")
```

Application logs include:
- Configuration values on each request
- Error details with full tracebacks
- OpenAI client creation events
- **Tool calling events**: All command execution attempts, successes, and failures

Example tool calling logs:
```
INFO: Attempting to execute command: whoami
INFO: Command executed successfully: whoami
WARNING: Command blocked: rm -rf /
ERROR: Command timed out: sleep 100
```

## Security Considerations

### Current Implementation

This application is designed for **local development and trusted networks**:

- ✅ No authentication required
- ✅ Configuration can be changed by any user
- ✅ API endpoint can be changed to any URL
- ✅ All errors exposed to frontend
- ✅ Tool calling enabled by default (can be disabled)

### Tool Calling Security

**Command Whitelist Approach:**

The system uses a strict whitelist to prevent dangerous operations:

```python
ALLOWED_COMMANDS = {
    'whoami', 'hostname', 'pwd', 'date', 'uptime',
    'ip addr', 'ip a', 'ifconfig',
    'df -h', 'free -h', 'uname -a',
    'ls', 'ls -la', 'ls -l'
}
```

**Security measures:**
1. **Whitelist validation**: Only explicitly allowed commands can execute
2. **Prefix matching**: Command must start with an allowed string
3. **Timeout protection**: 10-second maximum execution time
4. **Read-only commands**: No system-modifying operations allowed
5. **Comprehensive logging**: All attempts are logged (success or failure)
6. **Error containment**: Exceptions don't crash the server
7. **Result sanitization**: stdout/stderr captured safely

**What's blocked:**
- File modification: `rm`, `mv`, `cp`, `dd`, `chmod`, `chown`
- Process management: `kill`, `pkill`, `killall`
- Network operations: `curl`, `wget`, `nc`, `ssh`
- Package management: `apt`, `yum`, `pip install`
- System control: `reboot`, `shutdown`, `systemctl`
- Shell operations: `bash`, `sh`, pipes, redirects (unless in whitelist)

**Attack vectors mitigated:**
- Command injection via user input (LLM generates commands, not users)
- Privilege escalation (no `sudo`, `su`, or similar)
- Data exfiltration (no network commands)
- Resource exhaustion (timeout protection)
- System damage (no destructive commands)

**Residual risks:**
- LLM may be tricked into calling tools inappropriately
- Whitelisted commands could still leak sensitive info (e.g., `ls` showing private files)
- No rate limiting on command execution
- Commands run with same privileges as Flask process

### Production Recommendations

For production deployment, consider:

1. **Authentication**: Add user authentication (Flask-Login, OAuth)
2. **Configuration locking**: Restrict endpoint changes to admin users
3. **Rate limiting**: Prevent API abuse (Flask-Limiter)
4. **HTTPS**: Use TLS encryption (nginx reverse proxy)
5. **Input validation**: Sanitize user inputs
6. **Error sanitization**: Hide detailed errors from users
7. **CORS**: Configure appropriate CORS policies
8. **Tool calling controls**:
   - Require explicit user confirmation for tool calls
   - Add per-user rate limits on command execution
   - Run commands in sandboxed environment (Docker, chroot)
   - Implement audit logging to external system
   - Restrict tool calling to admin users only
   - Add command result filtering to prevent info leakage

## Performance Considerations

### Current Design

- **Stateless backend**: No session storage, easy to scale horizontally
- **2 Gunicorn workers**: Handles 2 concurrent requests
- **120s timeout**: Accommodates slow LLM responses (and tool execution)
- **Client-side history**: Reduces server memory usage
- **Synchronous tool execution**: Commands block until completion (max 10s)

### Bottlenecks

1. **LLM Response Time**: Slowest part of the system (5-30 seconds typical)
2. **Tool calling overhead**: Requires two LLM API calls instead of one
   - First call: ~5-10 seconds (LLM decides to use tool)
   - Command execution: <1 second typically (max 10s)
   - Second call: ~5-10 seconds (LLM formats results)
   - Total: 10-20 seconds for tool-calling requests vs 5-10 seconds for normal chat
3. **Growing History**: Payload size increases with conversation length
4. **Single LLM Server**: Backend can handle more load than LLM can process

### Scaling Options

To handle more load:
- **Horizontal scaling**: Run multiple Flask containers
- **Load balancing**: Distribute requests across multiple LLM servers
- **Response streaming**: Stream tokens as they're generated (requires API support)
- **History truncation**: Limit context window size

## Extension Points

### Adding New Features

**Conversation Persistence**:
- Add database (SQLite, PostgreSQL)
- Store conversations with user IDs
- Load previous conversations on startup

**Streaming Responses**:
- Use OpenAI streaming API
- Implement Server-Sent Events (SSE)
- Update UI as tokens arrive

**Multiple Conversations**:
- Add conversation switcher UI
- Store separate history arrays
- Allow creating/deleting threads

**Model Selection**:
- Fetch available models from `/v1/models`
- Add dropdown for model selection
- Allow per-conversation model choice

**System Prompts**:
- Add system message field
- Prepend to conversation history
- Store presets for different use cases