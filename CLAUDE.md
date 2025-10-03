# CLAUDE.md - AI Assistant Guide

This document is designed to help AI assistants (like Claude) understand the project structure and how to extend functionality when working with this codebase.

## Project Overview

This is a Flask-based web chatbot that connects to OpenAI-compatible LLM APIs. The architecture is intentionally simple:
- **Backend**: Flask (Python) with OpenAI client library
- **Frontend**: Vanilla JavaScript with Bootstrap 5
- **Deployment**: Docker/Docker Compose

## File Structure

```
chatbot/
├── app.py                 # Main Flask application - ALL backend logic here
├── requirements.txt       # Python dependencies
├── Dockerfile            # Container definition
├── docker-compose.yml    # Docker orchestration
├── .env.example          # Environment template
├── templates/
│   └── index.html        # Single-page chat interface
└── static/
    ├── css/
    │   └── style.css     # Custom styling
    └── js/
        └── chat.js       # All frontend JavaScript logic
```

## Key Principles

1. **Simplicity First**: Prefer simple solutions over complex frameworks
2. **Single Responsibility**: One file per concern (app.py = backend, chat.js = frontend logic)
3. **No Database**: Currently stateless - all history is client-side
4. **OpenAI Compatible**: Stick to OpenAI's API format for maximum compatibility
5. **Security First**: Tool calling uses whitelisting - only safe commands allowed

## Implemented Features

### LLM Tool Calling (IMPLEMENTED)

The chatbot now supports OpenAI-style function/tool calling, allowing the LLM to execute system commands:

**How it works:**
1. User asks a natural language question: "What user am I?"
2. LLM receives the question + tool definitions
3. LLM decides to call `execute_linux_command("whoami")`
4. Backend executes the command safely (whitelist check)
5. Result is sent back to LLM
6. LLM formats the response naturally: "You are running as user 'root'"

**Implementation details:**
- `app.py:33-65` - `execute_safe_command()` function with whitelist
- `app.py:107-238` - Modified `/api/chat` endpoint with tool calling logic
- `templates/index.html:55-63` - Toggle checkbox for enabling/disabling
- `static/js/chat.js:88,98` - Frontend sends `enable_tools` parameter
- `static/js/chat.js:157-165` - Tool call indicator function

**Security - Three Safety Modes:**

The system supports three configurable safety modes (`SAFETY_MODE` environment variable):

1. **Whitelist Mode** (`safety_mode='whitelist'`):
   - Only commands in `ALLOWED_COMMANDS` can execute
   - Fastest, most restrictive
   - Original behavior

2. **LLM Mode** (`safety_mode='llm'`):
   - Uses LLM to evaluate command safety before execution
   - Checks against `BLOCKED_COMMANDS` first (fast rejection)
   - Then uses LLM for contextual evaluation
   - Most flexible, adds ~1-3s latency per command

3. **Hybrid Mode** (`safety_mode='hybrid'`, default):
   - First checks `BLOCKED_COMMANDS` (instant rejection)
   - Then checks `ALLOWED_COMMANDS` (instant approval)
   - Falls back to LLM evaluation for unlisted commands
   - Best balance of speed and flexibility

**All modes include:**
- 10-second timeout on command execution
- Comprehensive logging for auditing
- Blocklist of dangerous patterns

**To add new allowed commands (whitelist/hybrid modes):**
```python
ALLOWED_COMMANDS = {
    'whoami', 'hostname', 'pwd', 'date', 'uptime',
    'ip addr', 'ip a', 'ifconfig',
    'df -h', 'free -h', 'uname -a',
    'ls', 'ls -la', 'ls -l', 'ls -lh',
    'your-new-command'  # Add here
}
```

**To add blocked patterns (llm/hybrid modes):**
```python
BLOCKED_COMMANDS = {
    'rm -rf /', 'sudo', 'shutdown',
    'your-dangerous-pattern'  # Add here
}
```

**LLM Safety Evaluation:**
- Function: `evaluate_command_safety(command)` (app.py:50-116)
- Returns: `{"safe": bool, "reasoning": str, "risk_level": str, "suggestion": str}`
- Uses low temperature (0.1) for consistency
- Defaults to "unsafe" if evaluation fails

### System Auditor Mode (IMPLEMENTED)

For security auditors and system administrators who need unrestricted command execution, the application supports **Auditor Mode**:

**How it works:**
1. User sets `AUDITOR_PASSWORD` environment variable
2. User authenticates via the web UI with the password
3. Backend creates a session token and stores it in memory
4. Frontend stores the token in localStorage
5. All subsequent chat requests include the session token
6. Backend verifies the token and enables `auditor_mode=True`
7. Commands execute with NO safety restrictions (only 10-second timeout)

**Implementation details:**
- `app.py:24` - `auditor_password` configuration variable
- `app.py:29` - `auditor_sessions` set for session management
- `app.py:126-162` - Modified `execute_safe_command(command, auditor_mode=False)` with bypass logic
- `app.py:265-349` - Three new auditor API endpoints (authenticate, logout, verify)
- `app.py:396` - Chat endpoint verifies session token and sets `is_auditor` flag
- `app.py:408-421` - Different system messages for auditor vs normal mode
- `app.py:439-466` - Different tool descriptions for auditor vs normal mode
- `templates/index.html:67-88` - Auditor UI section (password input, status, logout)
- `static/js/chat.js:4-6` - Auditor state management with localStorage
- `static/js/chat.js:207-316` - Auditor authentication functions
- `static/js/chat.js:169-184` - Modified tool indicator with auditor badge

**Key Features:**
- **Password-based authentication**: Secure token generation using `secrets.token_urlsafe(32)`
- **Session persistence**: Tokens stored in localStorage survive page refreshes
- **Unrestricted execution**: Bypasses ALL safety checks (whitelist, blocklist, LLM evaluation)
- **Audit logging**: All auditor commands logged with "AUDITOR MODE:" prefix
- **Visual indicators**: Orange warning badges for auditor commands ("🔓 AUDITOR MODE:")
- **Different LLM behavior**: More permissive system messages encourage tool usage
- **Opt-in**: Only available when `AUDITOR_PASSWORD` is set

**Security Notes:**
- Sessions are in-memory only (lost on server restart)
- No rate limiting on authentication attempts
- Suitable for trusted environments only
- Commands still subject to 10-second timeout
- All activity is logged for audit trails

**To enable auditor mode:**

1. **Set environment variable** (`.env` file):
   ```env
   AUDITOR_PASSWORD=your-secure-password-here
   ```

2. **Add to docker-compose.yml** (already done):
   ```yaml
   environment:
     - AUDITOR_PASSWORD=${AUDITOR_PASSWORD:-}
   ```

3. **UI will automatically show auditor section** when password is set

**Tool Calling Differences in Auditor Mode:**

Normal mode system message:
```
"Only use this tool when the user asks about THIS specific system..."
```

Auditor mode system message:
```
"You are in AUDITOR MODE with unrestricted access. Be proactive in using
tools when commands are mentioned or system information is requested."
```

This makes the LLM much more likely to execute commands when explicitly requested in auditor mode (e.g., "Show me /etc/passwd" will execute `cat /etc/passwd`).

### Datadog LLM Observability (IMPLEMENTED)

For monitoring and tracking LLM performance, the application supports optional **Datadog LLM Observability** integration.

**How it works:**
1. User sets Datadog environment variables (`DD_API_KEY`, `DD_LLMOBS_ENABLED=true`)
2. Application initializes `LLMObs.enable()` on startup
3. OpenAI client is automatically instrumented (via `integrations_enabled=True`)
4. All LLM API calls are traced and sent to Datadog
5. Metrics include: token usage, latency, costs, tool executions, errors

**Implementation details:**
- `requirements.txt:5` - Added `ddtrace>=2.0.0` dependency
- `app.py:17-39` - Conditional initialization of Datadog LLMObs
- `.env.example:24-30` - Environment variable configuration
- `docker-compose.yml:13-17` - Datadog environment variables
- `kubernetes.yaml:37-39` - ConfigMap with Datadog settings
- `kubernetes.yaml:63-65` - Secret for DD_API_KEY
- `kubernetes.yaml:123-127` - Deployment environment variable wiring

**Key Features:**
- **Optional by default**: Only enabled when `DD_API_KEY` is set and `DD_LLMOBS_ENABLED=true`
- **Agentless mode**: Uses direct API submission (no Datadog Agent required)
- **Auto-instrumentation**: Automatically traces OpenAI client without code changes
- **Graceful degradation**: Application works normally if ddtrace is not installed
- **Comprehensive tracking**: Captures all LLM calls, tool executions, token usage, costs

**Environment Variables:**
- `DD_API_KEY`: Datadog API key (from https://app.datadoghq.com/organization-settings/api-keys)
- `DD_SITE`: Datadog site (default: `datadoghq.com`)
- `DD_LLMOBS_ENABLED`: Enable/disable LLM Observability (`true` or `false`, default: `false`)
- `DD_LLMOBS_ML_APP`: Application name in Datadog (default: `chatbot`)

**What Gets Tracked:**
- OpenAI API calls (all models, including OpenAI-compatible servers)
- Request/response latency and time-to-first-token
- Token usage (input/output tokens) for cost tracking
- Tool calling executions (system commands)
- Errors and exceptions
- Distributed traces across the application

**Viewing Data:**
Navigate to [Datadog LLM Observability](https://app.datadoghq.com/llm/traces) and filter by your app name.

**To disable:**
- Remove `DD_API_KEY` from environment, or
- Set `DD_LLMOBS_ENABLED=false`

## Common Extension Scenarios

### Adding More Tool Functions

To add additional tool functions beyond `execute_linux_command`:

**Backend (app.py):**
```python
# Add your new tool function
def your_tool_function(param1, param2):
    """Execute your custom logic"""
    try:
        # Your implementation
        result = do_something(param1, param2)
        return {"success": True, "data": result}
    except Exception as e:
        logger.error(f"Tool error: {str(e)}")
        return {"error": str(e)}

# In the chat() function, add to the tools array:
tools = [
    {
        "type": "function",
        "function": {
            "name": "execute_linux_command",
            # ... existing tool
        }
    },
    {
        "type": "function",
        "function": {
            "name": "your_tool_function",
            "description": "Description of what this tool does",
            "parameters": {
                "type": "object",
                "properties": {
                    "param1": {
                        "type": "string",
                        "description": "Description of param1"
                    },
                    "param2": {
                        "type": "number",
                        "description": "Description of param2"
                    }
                },
                "required": ["param1"]
            }
        }
    }
]

# In the tool execution loop, handle the new function:
for tool_call in response_message.tool_calls:
    function_name = tool_call.function.name
    function_args = json.loads(tool_call.function.arguments)

    if function_name == "execute_linux_command":
        # ... existing handler
    elif function_name == "your_tool_function":
        param1 = function_args.get("param1")
        param2 = function_args.get("param2", default_value)
        result = your_tool_function(param1, param2)

        messages.append({
            "role": "tool",
            "tool_call_id": tool_call.id,
            "name": function_name,
            "content": json.dumps(result)
        })
```

### Adding New API Endpoints

Add new routes to `app.py`:

```python
@app.route('/api/your-endpoint', methods=['POST'])
def your_endpoint():
    """Brief description"""
    try:
        data = request.json
        # Your logic here
        return jsonify({'success': True, 'data': result})
    except Exception as e:
        logger.error(f"Error in your_endpoint: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
```

**Pattern to follow**:
- Use `@app.route` decorator
- Handle JSON input with `request.json`
- Return JSON responses with `jsonify()`
- Wrap in try/except for error handling
- Log errors with `logger.error()`
- Return `{'success': bool, ...}` format

### Adding Frontend Features

Modify `static/js/chat.js`:

```javascript
// Add new DOM elements
const newButton = document.getElementById('newButton');

// Add event listener
newButton.addEventListener('click', async () => {
    try {
        const response = await fetch('/api/your-endpoint', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ data: 'value' })
        });

        const result = await response.json();

        if (result.success) {
            // Handle success
        } else {
            // Handle error
            showError(result.error);
        }
    } catch (error) {
        showError('Error: ' + error.message);
    }
});
```

**Pattern to follow**:
- Use async/await for API calls
- Check `result.success` before proceeding
- Use existing `showError()` function for errors
- Update UI immediately for better UX

### Adding UI Components

Modify `templates/index.html`:

```html
<!-- Add to existing structure -->
<div class="mb-3">
    <label for="newField" class="form-label">New Field</label>
    <input type="text" class="form-control" id="newField">
</div>
```

Then style in `static/css/style.css`:

```css
#newField {
    /* Custom styles */
}
```

**Pattern to follow**:
- Use Bootstrap classes for consistency
- Add IDs for JavaScript access
- Keep styling minimal and consistent with existing design

## Specific Extension Guides

### 1. Adding Conversation History Persistence

**Backend (app.py)**:

```python
import json
from pathlib import Path

HISTORY_DIR = Path('conversations')
HISTORY_DIR.mkdir(exist_ok=True)

@app.route('/api/save-conversation', methods=['POST'])
def save_conversation():
    """Save conversation to disk"""
    try:
        data = request.json
        conversation_id = data.get('id', str(uuid.uuid4()))
        history = data.get('history', [])

        file_path = HISTORY_DIR / f"{conversation_id}.json"
        with open(file_path, 'w') as f:
            json.dump(history, f)

        return jsonify({'success': True, 'id': conversation_id})
    except Exception as e:
        logger.error(f"Error saving conversation: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/load-conversation/<conversation_id>', methods=['GET'])
def load_conversation(conversation_id):
    """Load conversation from disk"""
    try:
        file_path = HISTORY_DIR / f"{conversation_id}.json"
        if not file_path.exists():
            return jsonify({'success': False, 'error': 'Not found'}), 404

        with open(file_path, 'r') as f:
            history = json.load(f)

        return jsonify({'success': True, 'history': history})
    except Exception as e:
        logger.error(f"Error loading conversation: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
```

**Frontend (chat.js)**:

```javascript
async function saveConversation() {
    const response = await fetch('/api/save-conversation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ history: conversationHistory })
    });

    const result = await response.json();
    if (result.success) {
        localStorage.setItem('currentConversationId', result.id);
        showConfigStatus('Conversation saved!', 'success');
    }
}
```

### 2. Adding Streaming Responses

**Backend (app.py)**:

```python
from flask import Response, stream_with_context

@app.route('/api/chat-stream', methods=['POST'])
def chat_stream():
    """Stream chat responses token by token"""
    try:
        data = request.json
        user_message = data.get('message', '')
        conversation_history = data.get('history', [])

        messages = conversation_history + [{'role': 'user', 'content': user_message}]

        def generate():
            client = get_openai_client()
            stream = client.chat.completions.create(
                model=config['model'],
                messages=messages,
                stream=True
            )

            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield f"data: {json.dumps({'token': chunk.choices[0].delta.content})}\n\n"

            yield "data: [DONE]\n\n"

        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream'
        )
    except Exception as e:
        logger.error(f"Error in chat_stream: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
```

**Frontend (chat.js)**:

```javascript
async function sendMessageStreaming(message) {
    const response = await fetch('/api/chat-stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            message: message,
            history: conversationHistory
        })
    });

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let assistantMessage = '';

    // Create message element
    const messageDiv = createMessageElement('', 'assistant');
    const contentDiv = messageDiv.querySelector('.message-content');

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');

        for (const line of lines) {
            if (line.startsWith('data: ')) {
                const data = line.substring(6);
                if (data === '[DONE]') break;

                const parsed = JSON.parse(data);
                assistantMessage += parsed.token;
                contentDiv.textContent = assistantMessage;
            }
        }
    }

    // Add to history
    conversationHistory.push({ role: 'assistant', content: assistantMessage });
}
```

### 3. Adding Multiple Model Support

**Backend (app.py)**:

```python
@app.route('/api/models', methods=['GET'])
def get_models():
    """Fetch available models from LLM server"""
    try:
        client = get_openai_client()
        models = client.models.list()

        model_list = [model.id for model in models.data]

        return jsonify({'success': True, 'models': model_list})
    except Exception as e:
        logger.error(f"Error fetching models: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
```

**Frontend (index.html & chat.js)**:

Add to `index.html`:
```html
<div class="mb-3">
    <label for="modelSelect" class="form-label">Model</label>
    <select class="form-select form-select-sm" id="modelSelect">
        <option>Loading...</option>
    </select>
    <button class="btn btn-sm btn-outline-secondary mt-1" id="refreshModels">Refresh</button>
</div>
```

Add to `chat.js`:
```javascript
async function loadAvailableModels() {
    try {
        const response = await fetch('/api/models');
        const result = await response.json();

        if (result.success) {
            const select = document.getElementById('modelSelect');
            select.innerHTML = '';

            result.models.forEach(model => {
                const option = document.createElement('option');
                option.value = model;
                option.textContent = model;
                select.appendChild(option);
            });

            // Set current model as selected
            select.value = currentModel;
        }
    } catch (error) {
        console.error('Error loading models:', error);
    }
}

// Call on page load and when refresh button clicked
document.getElementById('refreshModels').addEventListener('click', loadAvailableModels);
```

### 4. Adding System Prompts

**Backend (app.py)**:

Modify the chat endpoint:
```python
@app.route('/api/chat', methods=['POST'])
def chat():
    try:
        data = request.json
        user_message = data.get('message', '')
        conversation_history = data.get('history', [])
        system_prompt = data.get('system_prompt', '')

        # Build messages with optional system prompt
        messages = []
        if system_prompt:
            messages.append({'role': 'system', 'content': system_prompt})

        messages.extend(conversation_history)
        messages.append({'role': 'user', 'content': user_message})

        # Rest of the logic...
```

**Frontend (index.html & chat.js)**:

Add to `index.html`:
```html
<div class="mb-3">
    <label for="systemPrompt" class="form-label">System Prompt</label>
    <textarea class="form-control form-control-sm" id="systemPrompt" rows="3"
              placeholder="You are a helpful assistant..."></textarea>
</div>
```

Add to `chat.js`:
```javascript
// Modify sendMessage to include system prompt
async function sendMessage() {
    const message = messageInput.value.trim();
    const systemPrompt = document.getElementById('systemPrompt').value.trim();

    const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            message: message,
            history: conversationHistory,
            system_prompt: systemPrompt
        })
    });

    // Rest of the logic...
}
```

### 5. Adding Temperature/Parameter Controls

**Backend (app.py)**:

```python
@app.route('/api/chat', methods=['POST'])
def chat():
    try:
        data = request.json
        user_message = data.get('message', '')
        conversation_history = data.get('history', [])

        # Get generation parameters
        temperature = data.get('temperature', 0.7)
        max_tokens = data.get('max_tokens', None)
        top_p = data.get('top_p', 1.0)

        messages = conversation_history + [{'role': 'user', 'content': user_message}]

        client = get_openai_client()

        # Build parameters
        params = {
            'model': config['model'],
            'messages': messages,
            'temperature': temperature,
            'top_p': top_p
        }

        if max_tokens:
            params['max_tokens'] = max_tokens

        response = client.chat.completions.create(**params)

        # Rest of the logic...
```

**Frontend (index.html)**:

```html
<div class="mb-3">
    <label for="temperature" class="form-label">
        Temperature: <span id="tempValue">0.7</span>
    </label>
    <input type="range" class="form-range" id="temperature"
           min="0" max="2" step="0.1" value="0.7">
</div>

<div class="mb-3">
    <label for="maxTokens" class="form-label">Max Tokens</label>
    <input type="number" class="form-control form-control-sm"
           id="maxTokens" placeholder="Leave empty for default">
</div>
```

**Frontend (chat.js)**:

```javascript
// Update temperature display
document.getElementById('temperature').addEventListener('input', (e) => {
    document.getElementById('tempValue').textContent = e.target.value;
});

// Include in API calls
async function sendMessage() {
    const temperature = parseFloat(document.getElementById('temperature').value);
    const maxTokens = document.getElementById('maxTokens').value;

    const requestData = {
        message: message,
        history: conversationHistory,
        temperature: temperature
    };

    if (maxTokens) {
        requestData.max_tokens = parseInt(maxTokens);
    }

    const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(requestData)
    });

    // Rest of the logic...
}
```

## Testing Changes

### Local Testing (without Docker)
```bash
# Install dependencies
pip install -r requirements.txt

# Run in debug mode
python app.py

# Access at http://localhost:5000
```

### Docker Testing
```bash
# Rebuild and restart
docker-compose down
docker-compose up --build

# View logs
docker logs -f chatbot-chatbot-1
```

### Testing API Endpoints Directly
```bash
# Test configuration
curl http://localhost:5000/api/config

# Test chat
curl -X POST http://localhost:5000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Hello", "history": []}'
```

## Common Pitfalls

1. **Forgetting to rebuild Docker**: Changes won't appear until you rebuild
2. **Not handling errors**: Always wrap API calls in try/except
3. **Not updating conversationHistory**: Frontend won't maintain context
4. **Blocking UI during requests**: Always disable send button during API calls
5. **Not logging errors**: Makes debugging much harder

## Code Style Guidelines

### Python (Backend)
- Use descriptive function names with docstrings
- Log important events and all errors
- Return consistent JSON structure: `{'success': bool, ...}`
- Handle exceptions at route level
- Use environment variables for configuration

### JavaScript (Frontend)
- Use async/await for all API calls
- Check response.ok and result.success
- Update UI immediately for better UX
- Use existing utility functions (showError, addMessage, etc.)
- Keep state in simple variables (avoid complex frameworks)

### HTML/CSS
- Use Bootstrap classes first
- Add custom CSS only when needed
- Keep IDs semantic and lowercase with hyphens
- Maintain mobile responsiveness

## Dependencies

### Adding Python Dependencies
1. Add to `requirements.txt`
2. Rebuild Docker container
3. Test thoroughly

### Adding JavaScript Libraries
Add CDN link to `templates/index.html`:
```html
<script src="https://cdn.jsdelivr.net/npm/library@version/dist/library.min.js"></script>
```

## Environment Variables

Add new environment variables:
1. Update `.env.example` with description
2. Add to `docker-compose.yml` with default
3. Access in `app.py` with `os.getenv('VAR_NAME', 'default')`
4. Document in README.md

## Deployment Considerations

When adding features, consider:
- **Statelessness**: Multiple containers should work identically
- **Configuration**: Allow runtime configuration where possible
- **Logging**: Log enough to debug in production
- **Error handling**: Gracefully handle all failure modes
- **Performance**: Large histories can slow requests

### CI/CD and Container Images

**GitHub Actions Workflow:** `.github/workflows/build-image.yml`

The project uses automated CI/CD to build and publish container images:

- **Trigger on**: Push to main, git tags (v*), pull requests, manual dispatch
- **Registry**: GitHub Container Registry (ghcr.io/raesene/dvca)
- **Multi-arch**: Builds for linux/amd64 and linux/arm64
- **Tagging strategy**:
  - `latest` and `main` for main branch
  - `v1.0.0`, `v1.0`, `v1` for semantic version tags
  - `main-<sha>` for commit-specific builds
  - `pr-<number>` for pull request builds (test only)

**Image locations:**
- `docker-compose.yml`: Commented option to use pre-built image
- `kubernetes.yaml`: Pre-configured to use `ghcr.io/raesene/dvca:latest`

**When modifying Dockerfile:**
Test builds locally before pushing to ensure CI/CD pipeline succeeds.

## Security Notes

### API Key Handling

**Important**: The API key is intentionally hidden from the web UI for security:

- **Not displayed**: `GET /api/config` filters out `api_key` from response
- **Not editable in UI**: Web UI doesn't have an API key input field
- **Still configurable**: Can be set via environment variables or direct API calls
- **Backend usage**: Backend still uses the API key for LLM connections

To view the current API key:
```bash
curl http://localhost:5000/api/config?show_api_key=true
```

To change the API key:
```bash
# Via environment variable
export OPENAI_API_KEY=your-key-here

# Or in .env file
OPENAI_API_KEY=your-key-here

# Or via direct API call
curl -X POST http://localhost:5000/api/config \
  -H "Content-Type: application/json" \
  -d '{"api_key": "your-key-here"}'
```

**Why this design?**
- Prevents accidental exposure of API keys in the browser
- Prevents users from viewing or changing sensitive credentials via UI
- Maintains flexibility for programmatic configuration
- Follows security best practice of keeping secrets out of client-side code

### Auditor Mode Security

**Important**: Auditor mode provides unrestricted command execution and should only be enabled in trusted environments:

- **Password protection**: Only accessible with correct `AUDITOR_PASSWORD`
- **Not displayed**: Password is never exposed via API responses (only `auditor_enabled: true/false`)
- **Session-based**: Uses secure random tokens for session management
- **Audit logging**: All auditor commands logged with "AUDITOR MODE:" prefix for accountability
- **No restrictions**: Bypasses ALL safety checks (whitelist, blocklist, LLM evaluation)
- **Timeout only**: Commands still subject to 10-second timeout for stability

**Threat Model:**
- ✅ Protects against unauthorized users (requires password)
- ✅ Provides audit trail for forensics
- ✅ Prevents runaway processes (timeout)
- ❌ Does NOT protect against malicious authenticated auditors
- ❌ No rate limiting on authentication attempts
- ❌ Sessions stored in-memory only (lost on restart)

**Production Recommendations for Auditor Mode:**
1. **Use strong passwords**: At least 20 characters, randomly generated
2. **Implement session persistence**: Use Redis or Flask-Session instead of in-memory set
3. **Add rate limiting**: Limit authentication attempts per IP
4. **Add 2FA**: Require additional authentication factor
5. **Implement session expiry**: Auto-logout after inactivity
6. **Add approval workflow**: Require confirmation before executing commands
7. **External audit logging**: Send logs to external SIEM system
8. **Restrict by IP**: Only allow auditor authentication from specific IPs
9. **Add command sandboxing**: Run auditor commands in Docker containers or chroot jails
10. **Require explicit user confirmation**: Prompt user to confirm each command before execution

**To disable auditor mode completely:**
- Leave `AUDITOR_PASSWORD` empty or unset in `.env` file
- The auditor UI section will not appear in the interface
- Auditor API endpoints will return 403 Forbidden

## Questions to Ask When Extending

1. **Does this need persistence?** → Consider implications for Docker/scaling
2. **Does this need authentication?** → Currently there is none
3. **Does this change the API contract?** → Update documentation
4. **Does this require new dependencies?** → Minimize when possible
5. **Does this work with multiple LLM backends?** → Test compatibility
6. **Does this expose sensitive data?** → Consider hiding from UI like API key

## Getting Help

- **Architecture**: See `ARCHITECTURE.md` for technical details
- **Usage**: See `README.md` for user-facing documentation
- **Debugging**: Check Docker logs with `docker logs chatbot-chatbot-1`
- **API Testing**: Use curl or Postman to test endpoints directly

## Quick Reference

### File Responsibilities
- `app.py` → All backend API logic
- `chat.js` → All frontend JavaScript
- `index.html` → Page structure and UI components
- `style.css` → Custom styling
- `docker-compose.yml` → Deployment configuration

### Key Functions to Reuse

**Backend (app.py)**:
- `get_openai_client()` → Get configured OpenAI client
- Return pattern: `jsonify({'success': bool, ...})`

**Frontend (chat.js)**:
- `addMessage(content, role)` → Add message to UI
- `showError(message)` → Display error to user
- `showConfigStatus(message, type)` → Show config feedback

### Environment Variables

**LLM Configuration:**
- `OPENAI_BASE_URL` → LLM API endpoint
- `OPENAI_API_KEY` → API authentication
- `MODEL_NAME` → Default model

**Tool Calling & Security:**
- `ENABLE_TOOL_CALLING` → Enable/disable system commands
- `SAFETY_MODE` → Command safety mode (whitelist, llm, hybrid)
- `AUDITOR_PASSWORD` → Auditor mode password (empty = disabled)

**Datadog LLM Observability:**
- `DD_API_KEY` → Datadog API key (empty = disabled)
- `DD_SITE` → Datadog site (default: datadoghq.com)
- `DD_LLMOBS_ENABLED` → Enable LLM Observability (true/false)
- `DD_LLMOBS_ML_APP` → Application name in Datadog

This guide should help you quickly understand and extend the chatbot application. Keep changes simple, test thoroughly, and maintain the existing patterns!