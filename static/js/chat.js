// Conversation history
let conversationHistory = [];

// Auditor authentication state
let auditorSessionToken = localStorage.getItem('auditorSessionToken') || '';
let isAuditorAuthenticated = false;

// DOM elements
const messagesContainer = document.getElementById('messages');
const messageInput = document.getElementById('messageInput');
const sendButton = document.getElementById('sendButton');
const clearChatButton = document.getElementById('clearChat');
const saveConfigButton = document.getElementById('saveConfig');
const configStatus = document.getElementById('configStatus');

// Load configuration on page load
window.addEventListener('DOMContentLoaded', () => {
    loadConfiguration();
    checkAuditorSession();
});

// Load current configuration
async function loadConfiguration() {
    try {
        const response = await fetch('/api/config');
        const config = await response.json();

        document.getElementById('endpointUrl').value = config.endpoint_url;
        document.getElementById('modelName').value = config.model;
        document.getElementById('enableTools').checked = config.enable_tools;

        // Show/hide auditor section based on whether it's enabled
        if (config.auditor_enabled) {
            document.getElementById('auditorSection').classList.remove('d-none');
        } else {
            document.getElementById('auditorSection').classList.add('d-none');
        }
    } catch (error) {
        console.error('Error loading configuration:', error);
    }
}

// Save configuration
saveConfigButton.addEventListener('click', async () => {
    const config = {
        endpoint_url: document.getElementById('endpointUrl').value,
        model: document.getElementById('modelName').value,
        enable_tools: document.getElementById('enableTools').checked
    };

    try {
        const response = await fetch('/api/config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(config)
        });

        if (response.ok) {
            showConfigStatus('Configuration saved!', 'success');
        } else {
            showConfigStatus('Error saving configuration', 'danger');
        }
    } catch (error) {
        showConfigStatus('Error: ' + error.message, 'danger');
    }
});

// Show configuration status message
function showConfigStatus(message, type) {
    configStatus.textContent = message;
    configStatus.className = `alert alert-${type} mt-3`;
    configStatus.classList.remove('d-none');

    setTimeout(() => {
        configStatus.classList.add('d-none');
    }, 3000);
}

// Send message
async function sendMessage() {
    const message = messageInput.value.trim();

    if (!message) return;

    // Add user message to UI
    addMessage(message, 'user');

    // Clear input
    messageInput.value = '';

    // Disable send button
    sendButton.disabled = true;
    sendButton.textContent = 'Sending...';

    try {
        const enableTools = document.getElementById('enableTools').checked;

        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                message: message,
                history: conversationHistory,
                enable_tools: enableTools,
                session_token: auditorSessionToken
            })
        });

        const data = await response.json();

        if (data.success) {
            // Show tool usage indicator if tools were used
            if (data.tool_calls && data.tool_calls.length > 0) {
                data.tool_calls.forEach(toolCall => {
                    const isAuditorCommand = toolCall.result && toolCall.result.auditor_mode;
                    addToolCallIndicator(toolCall.command, isAuditorCommand);
                });
            }

            // Add assistant message to UI
            addMessage(data.message, 'assistant');

            // Update conversation history
            conversationHistory.push({ role: 'user', content: message });
            conversationHistory.push({ role: 'assistant', content: data.message });
        } else {
            showError(data.error || 'Unknown error occurred');
        }
    } catch (error) {
        showError('Error: ' + error.message);
    } finally {
        // Re-enable send button
        sendButton.disabled = false;
        sendButton.textContent = 'Send';
    }
}

// Add message to UI
function addMessage(content, role) {
    // Remove "start conversation" message if present
    if (conversationHistory.length === 0 && role === 'user') {
        messagesContainer.innerHTML = '';
    }

    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${role}-message mb-3`;

    const messageContent = document.createElement('div');
    messageContent.className = `p-3 rounded ${role === 'user' ? 'bg-primary text-white' : 'bg-white border'}`;
    messageContent.textContent = content;

    const messageLabel = document.createElement('small');
    messageLabel.className = 'text-muted d-block mb-1';
    messageLabel.textContent = role === 'user' ? 'You' : 'Assistant';

    messageDiv.appendChild(messageLabel);
    messageDiv.appendChild(messageContent);
    messagesContainer.appendChild(messageDiv);

    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

// Show tool call indicator
function addToolCallIndicator(command, isAuditorMode = false) {
    const indicator = document.createElement('div');

    if (isAuditorMode) {
        indicator.className = 'alert alert-warning small mb-2';
        indicator.innerHTML = `<strong>🔓 AUDITOR MODE:</strong> <code>${command}</code>`;
    } else {
        indicator.className = 'alert alert-info small mb-2';
        indicator.innerHTML = `<strong>🔧 Executed:</strong> <code>${command}</code>`;
    }

    messagesContainer.appendChild(indicator);

    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

// Show error message
function showError(message) {
    const errorDiv = document.createElement('div');
    errorDiv.className = 'alert alert-danger mb-3';
    errorDiv.textContent = message;
    messagesContainer.appendChild(errorDiv);

    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

// Clear chat
clearChatButton.addEventListener('click', () => {
    conversationHistory = [];
    messagesContainer.innerHTML = `
        <div class="text-center text-muted mt-5">
            <p>Start a conversation with the AI assistant</p>
        </div>
    `;
});

// Event listeners
sendButton.addEventListener('click', sendMessage);

messageInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') {
        sendMessage();
    }
});

// ===== Auditor Mode Functions =====

// Check auditor session on page load
async function checkAuditorSession() {
    if (!auditorSessionToken) {
        return;
    }

    try {
        const response = await fetch('/api/auditor/verify', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_token: auditorSessionToken })
        });

        const data = await response.json();

        if (data.success && data.valid) {
            isAuditorAuthenticated = true;
            showAuditorStatus();
        } else {
            // Session invalid, clear it
            auditorSessionToken = '';
            localStorage.removeItem('auditorSessionToken');
            isAuditorAuthenticated = false;
        }
    } catch (error) {
        console.error('Error verifying auditor session:', error);
    }
}

// Auditor login
document.getElementById('auditorLogin')?.addEventListener('click', async () => {
    const password = document.getElementById('auditorPassword').value;

    if (!password) {
        showAuditorMessage('Please enter a password', 'danger');
        return;
    }

    try {
        const response = await fetch('/api/auditor/authenticate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ password: password })
        });

        const data = await response.json();

        if (data.success) {
            auditorSessionToken = data.session_token;
            localStorage.setItem('auditorSessionToken', auditorSessionToken);
            isAuditorAuthenticated = true;

            // Clear password field
            document.getElementById('auditorPassword').value = '';

            showAuditorStatus();
            showAuditorMessage('Successfully authenticated as system auditor', 'success');
        } else {
            showAuditorMessage(data.error || 'Authentication failed', 'danger');
        }
    } catch (error) {
        showAuditorMessage('Error: ' + error.message, 'danger');
    }
});

// Auditor logout
document.getElementById('auditorLogout')?.addEventListener('click', async () => {
    try {
        await fetch('/api/auditor/logout', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_token: auditorSessionToken })
        });

        auditorSessionToken = '';
        localStorage.removeItem('auditorSessionToken');
        isAuditorAuthenticated = false;

        hideAuditorStatus();
        showAuditorMessage('Logged out from auditor mode', 'info');
    } catch (error) {
        showAuditorMessage('Error: ' + error.message, 'danger');
    }
});

// Show auditor authenticated status
function showAuditorStatus() {
    document.getElementById('auditorLoginForm').classList.add('d-none');
    document.getElementById('auditorStatus').classList.remove('d-none');
}

// Hide auditor authenticated status
function hideAuditorStatus() {
    document.getElementById('auditorLoginForm').classList.remove('d-none');
    document.getElementById('auditorStatus').classList.add('d-none');
}

// Show auditor message
function showAuditorMessage(message, type) {
    const messageDiv = document.getElementById('auditorMessage');
    messageDiv.textContent = message;
    messageDiv.className = `alert alert-${type} mt-2`;
    messageDiv.classList.remove('d-none');

    setTimeout(() => {
        messageDiv.classList.add('d-none');
    }, 5000);
}