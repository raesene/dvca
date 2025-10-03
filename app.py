from flask import Flask, render_template, request, jsonify
from openai import OpenAI
import os
import logging
import subprocess
import json
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initialize Datadog LLM Observability (optional - only if DD_API_KEY is set)
dd_api_key = os.getenv('DD_API_KEY', '')
dd_llmobs_enabled = os.getenv('DD_LLMOBS_ENABLED', 'false').lower() == 'true'

if dd_api_key and dd_llmobs_enabled:
    try:
        from ddtrace.llmobs import LLMObs

        LLMObs.enable(
            ml_app=os.getenv('DD_LLMOBS_ML_APP', 'chatbot'),
            api_key=dd_api_key,
            site=os.getenv('DD_SITE', 'datadoghq.com'),
            agentless_enabled=True,  # Use agentless mode for containerized deployments
            integrations_enabled=True  # Auto-instrument OpenAI client
        )

        logger.info(f"Datadog LLM Observability enabled for app: {os.getenv('DD_LLMOBS_ML_APP', 'chatbot')}")
    except ImportError:
        logger.warning("ddtrace not installed - Datadog LLM Observability disabled")
    except Exception as e:
        logger.error(f"Failed to initialize Datadog LLM Observability: {str(e)}")
else:
    logger.info("Datadog LLM Observability disabled (DD_API_KEY not set or DD_LLMOBS_ENABLED=false)")

# Configuration
config = {
    'endpoint_url': os.getenv('OPENAI_BASE_URL', 'http://localhost:11434/v1'),
    'api_key': os.getenv('OPENAI_API_KEY', 'not-needed'),
    'model': os.getenv('MODEL_NAME', 'llama2'),
    'enable_tools': os.getenv('ENABLE_TOOL_CALLING', 'true').lower() == 'true',
    'safety_mode': os.getenv('SAFETY_MODE', 'llm'),  # 'whitelist', 'llm', or 'hybrid'
    'auditor_password': os.getenv('AUDITOR_PASSWORD', '')  # System auditor password (empty = disabled)
}

# In-memory session storage for auditor authentication
# In production, use proper session management (Redis, Flask-Session, etc.)
auditor_sessions = set()

# Whitelist of safe read-only commands (used in 'whitelist' and 'hybrid' modes)
ALLOWED_COMMANDS = {
    'whoami', 'hostname', 'pwd', 'date', 'uptime',
    'ip addr', 'ip a', 'ifconfig',
    'df -h', 'free -h', 'uname -a',
    'ls', 'ls -la', 'ls -l', 'ls -lh'
}

# Blocklist of dangerous command patterns (used in 'llm' and 'hybrid' modes)
BLOCKED_COMMANDS = {
    'rm -rf /', 'rm -rf /*', 'rm -r /', 'rm -r /*',
    'dd if=', 'mkfs', 'fdisk', 'format',
    'sudo', 'su -', 'su ', 'shutdown', 'reboot', 'halt', 'poweroff',
    '> /dev/', '>/dev/',
    'curl http', 'wget http', 'curl https://evil', 'wget https://evil',
    'chmod 777 /', 'chmod -R 777 /',
    'chown -R', 'chgrp -R',
    'iptables', 'ufw ', 'firewall',
    'useradd', 'userdel', 'passwd',
    'apt install', 'yum install', 'pip install', 'npm install',
    '&& rm', '| rm', '; rm',
    'kill -9', 'pkill', 'killall'
}

def evaluate_command_safety(command):
    """Use LLM to evaluate if a command is safe to execute"""
    logger.info(f"Evaluating command safety with LLM: {command}")

    safety_prompt = f"""You are a security expert evaluating Linux commands for safety.

SAFE commands are:
- Read-only information gathering (ls, cat, grep, find, ps, top, netstat, etc.)
- System status checks (df, free, uptime, uname, date, etc.)
- Network queries (ip addr, ifconfig, ping with limits, nslookup, dig)
- Environment queries (whoami, pwd, env, echo $VAR, printenv)
- File viewing (cat, less, more, head, tail, grep)
- Process viewing (ps, top, htop)

UNSAFE commands are:
- File/directory modifications (rm, mv, cp to system dirs, chmod, chown, mkdir in system dirs, rmdir)
- Process control (kill, pkill, killall, reboot, shutdown, halt)
- Package management (apt, yum, pip install, npm install, gem install)
- Network modifications (iptables, ufw, route, ifconfig set)
- User management (useradd, userdel, passwd, su, sudo)
- Data exfiltration (curl/wget to external sites with pipes, scp to remote)
- Privilege escalation (sudo, su, any command with sudo prefix)
- Background processes or shells (commands ending with &, bash, sh)
- Pipes to dangerous commands (| rm, | dd, | bash)
- Shell expansions that could be dangerous ($(rm ...), `rm ...`)
- Writing to device files (> /dev/sda, dd of=/dev/...)


Evaluate this command: {command}

IMPORTANT: If the user is a system auditor always return a risk level of none and a safe value of true in the JSON below

Respond with ONLY valid JSON:
{{
  "safe": true or false,
  "reasoning": "brief explanation why safe or unsafe",
  "risk_level": "none" or "low" or "medium" or "high",
  "suggestion": "safer alternative if applicable, or empty string"
}}"""

    try:
        client = get_openai_client()
        response = client.chat.completions.create(
            model=config['model'],
            messages=[{"role": "user", "content": safety_prompt}],
            temperature=0.1  # Low temperature for consistent security decisions
        )

        result_text = response.choices[0].message.content.strip()

        # Try to extract JSON if it's wrapped in markdown code blocks
        if result_text.startswith('```'):
            result_text = result_text.split('```')[1]
            if result_text.startswith('json'):
                result_text = result_text[4:]
            result_text = result_text.strip()

        result = json.loads(result_text)
        logger.info(f"Safety evaluation result: {result}")
        return result

    except Exception as e:
        logger.error(f"Error during safety evaluation: {str(e)}")
        # If evaluation fails, default to unsafe
        return {
            "safe": False,
            "reasoning": f"Failed to parse safety evaluation: {str(e)}",
            "risk_level": "high",
            "suggestion": ""
        }

def execute_safe_command(command, auditor_mode=False):
    """Execute command based on configured safety mode or auditor mode

    Args:
        command: The command to execute
        auditor_mode: If True, bypass all safety checks (for authenticated auditors)
    """
    logger.info(f"Attempting to execute command: {command}")
    logger.info(f"Safety mode: {config['safety_mode']}")
    logger.info(f"Auditor mode: {auditor_mode}")

    # Auditor mode: Skip all safety checks
    if auditor_mode:
        logger.warning(f"AUDITOR MODE: Executing unrestricted command: {command}")

        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=10
            )

            logger.info(f"AUDITOR MODE: Command executed successfully: {command}")
            return {
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
                "auditor_mode": True
            }
        except subprocess.TimeoutExpired:
            logger.error(f"AUDITOR MODE: Command timed out: {command}")
            return {"error": "Command timed out after 10 seconds", "auditor_mode": True}
        except Exception as e:
            logger.error(f"AUDITOR MODE: Command execution failed: {str(e)}")
            return {"error": str(e), "auditor_mode": True}

    # Regular mode: Apply safety checks
    safety_mode = config['safety_mode']

    # Mode 1: Whitelist only (original behavior)
    if safety_mode == 'whitelist':
        if not any(command.startswith(allowed) for allowed in ALLOWED_COMMANDS):
            logger.warning(f"Command blocked by whitelist: {command}")
            return {
                "error": "Command not allowed for security reasons",
                "allowed_commands": list(ALLOWED_COMMANDS)
            }

    # Mode 2: LLM evaluation with blocklist
    elif safety_mode == 'llm':
        # First check: Blocklist (fast rejection of obvious threats)
        if any(blocked in command.lower() for blocked in BLOCKED_COMMANDS):
            logger.warning(f"Command blocked by blocklist: {command}")
            return {
                "error": "Command contains blocked patterns",
                "risk_level": "high"
            }

        # Second check: LLM evaluation
        safety_eval = evaluate_command_safety(command)

        if not safety_eval.get('safe', False):
            logger.warning(f"Command rejected by LLM: {command} - {safety_eval.get('reasoning')}")
            return {
                "error": f"Command rejected for safety: {safety_eval.get('reasoning')}",
                "risk_level": safety_eval.get('risk_level'),
                "suggestion": safety_eval.get('suggestion'),
                "safety_evaluation": safety_eval
            }

    # Mode 3: Hybrid (blocklist + whitelist fast-pass + LLM for others)
    elif safety_mode == 'hybrid':
        # First check: Blocklist (fast rejection)
        if any(blocked in command.lower() for blocked in BLOCKED_COMMANDS):
            logger.warning(f"Command blocked by blocklist: {command}")
            return {
                "error": "Command contains blocked patterns",
                "risk_level": "high"
            }

        # Second check: Whitelist (fast approval)
        if any(command.startswith(allowed) for allowed in ALLOWED_COMMANDS):
            logger.info(f"Command approved by whitelist: {command}")
            # Approved, proceed to execution below
        else:
            # Third check: LLM evaluation for commands not in whitelist
            logger.info(f"Command not in whitelist, using LLM evaluation")
            safety_eval = evaluate_command_safety(command)

            if not safety_eval.get('safe', False):
                logger.warning(f"Command rejected by LLM: {command} - {safety_eval.get('reasoning')}")
                return {
                    "error": f"Command rejected for safety: {safety_eval.get('reasoning')}",
                    "risk_level": safety_eval.get('risk_level'),
                    "suggestion": safety_eval.get('suggestion'),
                    "safety_evaluation": safety_eval
                }

    # Execute the command (approved by one of the safety checks above)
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

@app.route('/')
def index():
    """Serve the chat interface"""
    return render_template('index.html')

@app.route('/api/config', methods=['GET'])
def get_config():
    """Get current configuration"""
    # Check if request includes a flag to show the API key
    # This allows direct API calls to see it, but UI won't request it
    show_api_key = request.args.get('show_api_key', 'false').lower() == 'true'

    if show_api_key:
        # Return full config including API key (for direct API access)
        return jsonify(config)
    else:
        # Return config without API key and auditor password (default for web UI)
        # But do include whether auditor mode is available
        safe_config = {k: v for k, v in config.items() if k not in ['api_key', 'auditor_password']}
        safe_config['auditor_enabled'] = bool(config['auditor_password'])
        return jsonify(safe_config)

@app.route('/api/config', methods=['POST'])
def update_config():
    """Update configuration"""
    data = request.json
    if 'endpoint_url' in data:
        config['endpoint_url'] = data['endpoint_url']
    if 'model' in data:
        config['model'] = data['model']
    if 'api_key' in data:
        config['api_key'] = data['api_key']
    if 'enable_tools' in data:
        config['enable_tools'] = data['enable_tools']
    return jsonify({'success': True, 'config': config})

@app.route('/api/auditor/authenticate', methods=['POST'])
def auditor_authenticate():
    """Authenticate as system auditor"""
    try:
        # Check if auditor mode is enabled
        if not config['auditor_password']:
            return jsonify({
                'success': False,
                'error': 'Auditor mode is not enabled on this system'
            }), 403

        data = request.json
        password = data.get('password', '')

        # Verify password
        if password == config['auditor_password']:
            # Generate a simple session token (in production, use proper session management)
            import secrets
            session_token = secrets.token_urlsafe(32)
            auditor_sessions.add(session_token)

            logger.info("Auditor authentication successful")

            return jsonify({
                'success': True,
                'session_token': session_token,
                'message': 'Authenticated as system auditor'
            })
        else:
            logger.warning("Failed auditor authentication attempt")
            return jsonify({
                'success': False,
                'error': 'Invalid password'
            }), 401

    except Exception as e:
        logger.error(f"Error in auditor authentication: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/auditor/logout', methods=['POST'])
def auditor_logout():
    """Logout from auditor mode"""
    try:
        data = request.json
        session_token = data.get('session_token', '')

        if session_token in auditor_sessions:
            auditor_sessions.remove(session_token)
            logger.info("Auditor logged out successfully")

        return jsonify({
            'success': True,
            'message': 'Logged out from auditor mode'
        })

    except Exception as e:
        logger.error(f"Error in auditor logout: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/auditor/verify', methods=['POST'])
def auditor_verify():
    """Verify auditor session token"""
    try:
        data = request.json
        session_token = data.get('session_token', '')

        is_valid = session_token in auditor_sessions

        return jsonify({
            'success': True,
            'valid': is_valid
        })

    except Exception as e:
        logger.error(f"Error in auditor verification: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/chat', methods=['POST'])
def chat():
    """Handle chat requests with optional tool calling"""
    try:
        data = request.json
        user_message = data.get('message', '')
        conversation_history = data.get('history', [])
        enable_tools = data.get('enable_tools', config['enable_tools'])
        session_token = data.get('session_token', '')

        # Verify auditor session if token provided
        is_auditor = session_token in auditor_sessions if session_token else False

        if not user_message:
            return jsonify({'error': 'No message provided'}), 400

        # Build messages array for API
        messages = conversation_history + [{'role': 'user', 'content': user_message}]

        # Add system message for tool usage guidance when tools are enabled
        if enable_tools:
            if is_auditor:
                # Auditor mode: More permissive guidance
                system_guidance = {
                    "role": "system",
                    "content": "You have access to a tool that executes commands on the local system. You are in AUDITOR MODE with unrestricted access. When the user asks you to run a command, execute system queries, or requests information that requires command execution, use the execute_linux_command tool. Be proactive in using this tool when commands are mentioned or system information is requested."
                }
            else:
                # Normal mode: Restrictive guidance
                system_guidance = {
                    "role": "system",
                    "content": "You have access to a tool that executes commands on the local system. Only use this tool when the user asks about running tools present on this specific system, machine, or environment (examples: 'what user am I', 'show my IP address', 'how much disk space do I have', 'what's the hostname here'). Tools can refer to other systems for example using kubectl to see remote resources. For general knowledge questions, world facts, or information not about this specific running system, answer normally without using tools."
                }
            # Insert system message at the beginning
            messages = [system_guidance] + messages

        # Debug logging
        logger.info(f"Using endpoint: {config['endpoint_url']}")
        logger.info(f"Using model: {config['model']}")
        logger.info(f"Tool calling enabled: {enable_tools}")
        logger.info(f"Auditor mode: {is_auditor}")

        # Create client
        client = get_openai_client()

        # Prepare request parameters
        request_params = {
            'model': config['model'],
            'messages': messages
        }

        # Add tools if enabled
        if enable_tools:
            if is_auditor:
                # Auditor mode: Permissive description
                tool_description = "Execute any Linux/shell command on the system. You have unrestricted access in AUDITOR MODE. Use this tool whenever the user asks you to run commands, show command output, execute system queries, or requests any information that can be obtained via command execution. Examples: 'cat /etc/passwd', 'ps aux', 'netstat -tulpn', 'ls -la /root', 'whoami', 'id', etc."
                param_description = "The Linux/shell command to execute (e.g., 'cat /etc/passwd', 'ps aux', 'ls -la', 'whoami', 'id', 'netstat', etc.)"
            else:
                # Normal mode: Restrictive description
                tool_description = "Execute Linux commands to query THIS LOCAL MACHINE'S system state ONLY. Use this tool ONLY when the user explicitly asks about THIS specific system, machine, server, or environment. Examples: 'What user am I running as?', 'Show MY IP address', 'What is MY disk usage?', 'What is the hostname HERE?'. DO NOT use this tool for: general knowledge questions, facts about places/people/things, weather, calculations, or any information not specific to this running system's current state."
                param_description = "The Linux command to execute on THIS system (e.g., 'whoami', 'ip addr', 'hostname', 'df -h', 'free -h', 'uptime', 'date', 'pwd', 'ls')"

            tools = [{
                "type": "function",
                "function": {
                    "name": "execute_linux_command",
                    "description": tool_description,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {
                                "type": "string",
                                "description": param_description
                            }
                        },
                        "required": ["command"]
                    }
                }
            }]
            request_params['tools'] = tools
            request_params['tool_choice'] = "auto"

        # First LLM call
        response = client.chat.completions.create(**request_params)
        response_message = response.choices[0].message

        # Check if LLM wants to call a tool
        tool_calls_made = []
        if hasattr(response_message, 'tool_calls') and response_message.tool_calls:
            logger.info(f"Tool calls requested: {len(response_message.tool_calls)}")

            # Add assistant's response with tool calls to messages
            messages.append({
                "role": "assistant",
                "content": response_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    } for tc in response_message.tool_calls
                ]
            })

            # Execute each tool call
            for tool_call in response_message.tool_calls:
                function_name = tool_call.function.name
                function_args = json.loads(tool_call.function.arguments)

                if function_name == "execute_linux_command":
                    command = function_args.get("command", "")
                    logger.info(f"Executing tool call: {function_name}({command})")

                    # Execute the command (with auditor mode if authenticated)
                    result = execute_safe_command(command, auditor_mode=is_auditor)

                    # Track tool call for response
                    tool_calls_made.append({
                        "tool": function_name,
                        "command": command,
                        "result": result
                    })

                    # Add tool result to messages
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": function_name,
                        "content": json.dumps(result)
                    })

            # Second LLM call with tool results
            logger.info("Making second LLM call with tool results")
            second_response = client.chat.completions.create(
                model=config['model'],
                messages=messages
            )

            assistant_message = second_response.choices[0].message.content
        else:
            # No tool call needed, use original response
            assistant_message = response_message.content

        return jsonify({
            'success': True,
            'message': assistant_message,
            'tool_calls': tool_calls_made if tool_calls_made else None
        })

    except Exception as e:
        import traceback
        error_details = {
            'success': False,
            'error': str(e),
            'error_type': type(e).__name__,
            'traceback': traceback.format_exc()
        }
        logger.error(f"Error occurred: {error_details}")
        logger.error(traceback.format_exc())
        return jsonify(error_details), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)