# Damn Vulnerable Chat Bot

This is a very vulnerable chat bot application, useful for testing things like prompt injection. It was coded using an LLM, which notably wasn't told directly to make things insecure :D 

**Do Not** run this application exposed to the Internet
**Do Not** Put any sensitive information into this application

## Features

- 🎨 Clean, responsive Bootstrap UI
- 🔧 Configurable endpoint and model selection
- 💬 Real-time chat with conversation history
- 🛠️ **LLM Tool Calling** - Execute system commands through natural language
- 🔓 **System Auditor Mode** - Unrestricted command execution for authenticated auditors
- 📊 **Datadog LLM Observability** - Track LLM performance, costs, and token usage (optional)
- 🐳 Docker and Kubernetes deployment ready
- ☸️ Production-ready Kubernetes manifests with auto-scaling, ingress, and security
- 🔌 Compatible with any OpenAI-compatible API (Ollama, LM Studio, etc.)

## Quick Start

### Prerequisites

- Docker and Docker Compose
- A running OpenAI-compatible LLM server (e.g., Ollama, LM Studio, vLLM)

### Installation

1. **Clone or navigate to the project directory**

2. **Configure your environment** (optional)
   ```bash
   cp .env.example .env
   ```

   Edit `.env` to set your default configuration:
   ```env
   OPENAI_BASE_URL=http://localhost:11434/v1
   OPENAI_API_KEY=not-needed
   MODEL_NAME=meta/llama-3.3-70b
   ```

3. **Start the application**
   ```bash
   docker-compose up --build
   ```

4. **Access the interface**
   Open your browser to http://localhost:5000

### Docker on MacOS Note

If running on MacOS and connecting to a local network LLM server, you may need to grant Docker network access:
1. Go to System Preferences → Privacy & Security → Local Network
2. Enable network access for Docker

## Usage

### Basic Chat

1. Open http://localhost:5000 in your browser
2. Type your message in the input field at the bottom
3. Press Enter or click "Send"
4. The AI will respond based on your configured model

### Configuration

Use the sidebar on the right to configure:

- **Endpoint URL**: The base URL of your OpenAI-compatible API
  - For Ollama: `http://localhost:11434/v1`
  - For LM Studio: `http://localhost:1234/v1`

- **Model Name**: The model identifier to use
  - Example: `meta/llama-3.3-70b`
  - For Ollama: `llama2`, `mistral`, etc.

- **Enable System Commands**: Toggle to enable/disable LLM tool calling
  - When enabled, the AI can execute safe Linux commands
  - Uses natural language - ask "What user am I?" instead of typing commands
  - Only whitelisted read-only commands are allowed

**Note:** The API key is not configurable through the web UI for security reasons. It must be set via the `.env` file or environment variables. To view the current API key value, use: `curl http://localhost:5000/api/config?show_api_key=true`. It can be changed programmatically via direct API calls if needed.

After changing configuration, click **Save Configuration** to apply changes.

### System Commands (Tool Calling)

When enabled, you can ask the AI questions about your system in natural language:

**Example queries:**
- "What user am I running as?"
- "Show me my IP address"
- "What's the hostname of this machine?"
- "How much disk space do I have?"
- "What's the current date and time?"
- "List files in the current directory"

The AI will automatically execute appropriate commands (like `whoami`, `ip addr`, `hostname`, `df -h`) and format the results in natural language.

**Security:** The application uses a configurable safety system to protect against dangerous commands:

- **LLM Mode** (`SAFETY_MODE=llm`): Uses AI to evaluate each command for safety (most flexible)
- **Hybrid Mode** (`SAFETY_MODE=hybrid`): Combines whitelist fast-pass with LLM evaluation for unlisted commands (recommended, default)

All modes block obviously dangerous patterns (rm -rf, sudo, etc.) and prevent system modifications. You can configure the safety mode in your `.env` file.

### System Auditor Mode

For advanced users who need unrestricted command execution (e.g., security auditors, system administrators), the application supports **Auditor Mode**:

**Setup:**
1. Set an auditor password in your `.env` file:
   ```env
   AUDITOR_PASSWORD=your-secure-password-here
   ```

2. Restart the application

3. The "System Auditor Mode" section will appear in the sidebar

**Usage:**
1. Enter your auditor password in the sidebar
2. Click "Authenticate as Auditor"
3. Once authenticated, you can ask the AI to execute ANY command without restrictions:
   - "Show me the contents of /etc/passwd"
   - "Run ps aux to see all processes"
   - "Execute netstat -tulpn"
   - "List all files in /root with ls -la /root"

**Visual Indicators:**
- Commands executed in auditor mode show a warning badge: "🔓 AUDITOR MODE: command"
- The sidebar displays "🔓 Auditor Mode Active" when authenticated

**Security Notes:**
- Auditor mode bypasses ALL safety restrictions
- All auditor commands are logged with "AUDITOR MODE:" prefix for audit trails
- Sessions persist across page refreshes via localStorage
- Click "Logout" to exit auditor mode and restore normal restrictions
- If no `AUDITOR_PASSWORD` is set, auditor mode is completely disabled

**⚠️ Warning:** Auditor mode provides unrestricted system access. Only enable this feature in trusted environments and use strong passwords.

### Clear Chat

Click the **Clear Chat** button in the sidebar to start a new conversation.

## Datadog LLM Observability

The chatbot supports optional integration with **Datadog LLM Observability** to track and monitor your LLM application's performance, costs, and behavior.

### What Gets Tracked

When enabled, Datadog automatically captures:
- **LLM API calls**: All OpenAI-compatible API requests and responses
- **Token usage**: Input/output tokens for cost tracking
- **Latency metrics**: Request duration and time-to-first-token
- **Tool executions**: System commands executed via tool calling
- **Error tracking**: Failed requests and exceptions
- **Traces**: Full distributed tracing across your application

### Enabling LLM Observability

**1. Get Your Datadog API Key**
- Sign up at [Datadog](https://www.datadoghq.com/) if you don't have an account
- Navigate to [Organization Settings → API Keys](https://app.datadoghq.com/organization-settings/api-keys)
- Create or copy your API key

**2. Configure Environment Variables**

Add to your `.env` file:
```env
DD_API_KEY=your-datadog-api-key-here
DD_SITE=datadoghq.com
DD_LLMOBS_ENABLED=true
DD_LLMOBS_ML_APP=chatbot
```

For **Docker Compose**, these are automatically picked up from `.env`.

For **Kubernetes**, update the Secret:
```bash
kubectl create secret generic chatbot-secrets \
  --from-literal=DD_API_KEY=your-datadog-api-key \
  -n chatbot --dry-run=client -o yaml | kubectl apply -f -

# Also update ConfigMap to enable:
kubectl patch configmap chatbot-config -n chatbot \
  --type merge -p '{"data":{"DD_LLMOBS_ENABLED":"true"}}'
```

**3. Restart the Application**

```bash
# Docker Compose
docker-compose down && docker-compose up --build

# Kubernetes
kubectl rollout restart deployment/chatbot -n chatbot
```

### Viewing Your Data

1. Go to [Datadog LLM Observability](https://app.datadoghq.com/llm/traces)
2. Filter by your app name (default: `chatbot`)
3. View traces, spans, metrics, and costs

### Disabling LLM Observability

To disable, either:
- Remove `DD_API_KEY` from environment variables, or
- Set `DD_LLMOBS_ENABLED=false`

The application continues to work normally without Datadog configured.

## Running Without Docker

If you prefer to run the application directly with Python:

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment**
   ```bash
   cp .env.example .env
   # Edit .env with your settings
   ```

3. **Run the application**
   ```bash
   python app.py
   ```

4. **Access at http://localhost:5000**

## Kubernetes Deployment

Deploy the chatbot to a Kubernetes cluster for production-ready, scalable deployment.

### Prerequisites

- `kubectl` installed and configured to access your cluster
- A Kubernetes cluster (local or cloud: GKE, EKS, AKS, etc.)
- Docker image built and available to your cluster

### Step 1: Prepare Docker Image

**Option A: Use Pre-built Image from GitHub (Recommended)**

The project automatically builds and publishes container images to GitHub Container Registry via GitHub Actions on every push to main.

The `kubernetes.yaml` is already configured to use the latest published image:
```yaml
image: ghcr.io/raesene/dvca:latest
```

No changes needed! Skip to Step 2.

Available image tags:
- `latest` - Latest build from main branch
- `main` - Same as latest
- `v1.0.0`, `v1.0`, `v1` - Semantic version tags (if using git tags)
- `main-<sha>` - Specific commit SHA

**Option B: Build and Push Custom Image**

```bash
# Build the image
docker build -t your-registry/chatbot:latest .

# Push to your container registry
docker push your-registry/chatbot:latest
```

Then update `kubernetes.yaml` line 100:
```yaml
image: your-registry/chatbot:latest  # Change this
imagePullPolicy: Always
```

**Option C: Use Local Image (For local clusters like Docker Desktop, Minikube, Kind)**

```bash
# Build the image
docker build -t chatbot:latest .

# For Minikube, load the image
minikube image load chatbot:latest

# For Kind
kind load docker-image chatbot:latest
```

Then update `kubernetes.yaml` line 100:
```yaml
image: chatbot:latest
imagePullPolicy: IfNotPresent
```

### Step 2: Configure Secrets

Create secrets with your API keys and passwords:

```bash
# Create the chatbot namespace
kubectl create namespace chatbot

# Create secrets
kubectl create secret generic chatbot-secrets \
  --from-literal=OPENAI_API_KEY=not-needed \
  --from-literal=AUDITOR_PASSWORD=your-secure-password \
  --from-literal=DD_API_KEY=your-datadog-api-key \
  -n chatbot
```

**Note:** For production, use proper secret management (e.g., Sealed Secrets, External Secrets Operator, or cloud provider secret managers).

### Step 3: Configure Settings (Optional)

Customize the ConfigMap in `kubernetes.yaml` before deployment:

```yaml
data:
  # Your LLM server endpoint
  OPENAI_BASE_URL: "http://your-llm-server:1234/v1"
  MODEL_NAME: "your-model-name"

  # Enable Datadog LLM Observability
  DD_LLMOBS_ENABLED: "true"
  DD_LLMOBS_ML_APP: "chatbot-production"
```

Or update after deployment:
```bash
kubectl patch configmap chatbot-config -n chatbot \
  --type merge -p '{"data":{"OPENAI_BASE_URL":"http://your-server:1234/v1"}}'
```

### Step 4: Deploy to Kubernetes

```bash
# Apply all resources
kubectl apply -f kubernetes.yaml

# Verify deployment
kubectl get all -n chatbot

# Check pod status
kubectl get pods -n chatbot

# View logs
kubectl logs -f deployment/chatbot -n chatbot
```

Expected output:
```
NAME                           READY   STATUS    RESTARTS   AGE
pod/chatbot-xxxxxxxxxx-xxxxx   1/1     Running   0          30s
pod/chatbot-xxxxxxxxxx-xxxxx   1/1     Running   0          30s
```

### Step 5: Access the Application

**Option A: Port Forward (Development/Testing)**

```bash
kubectl port-forward service/chatbot 5000:5000 -n chatbot
```

Then open http://localhost:5000 in your browser.

### Step 6: Update Configuration

**Update ConfigMap values:**
```bash
kubectl edit configmap chatbot-config -n chatbot

# Or patch specific values
kubectl patch configmap chatbot-config -n chatbot \
  --type merge -p '{"data":{"MODEL_NAME":"new-model"}}'
```

**Update Secret values:**
```bash
kubectl create secret generic chatbot-secrets \
  --from-literal=OPENAI_API_KEY=new-key \
  --from-literal=AUDITOR_PASSWORD=new-password \
  --from-literal=DD_API_KEY=new-dd-key \
  -n chatbot --dry-run=client -o yaml | kubectl apply -f -
```

**Restart pods to apply changes:**
```bash
kubectl rollout restart deployment/chatbot -n chatbot
```

### Step 7: Scaling

**Manual scaling:**
```bash
# Scale to 5 replicas
kubectl scale deployment chatbot --replicas=5 -n chatbot

# Verify
kubectl get deployment chatbot -n chatbot
```

**Auto-scaling (HorizontalPodAutoscaler):**

Uncomment the HPA section in `kubernetes.yaml` and apply:
```bash
kubectl apply -f kubernetes.yaml

# Check autoscaler status
kubectl get hpa -n chatbot
```

### Step 8: Monitoring

**View pod logs:**
```bash
# All pods
kubectl logs -f deployment/chatbot -n chatbot

# Specific pod
kubectl logs -f pod/chatbot-xxxxxxxxxx-xxxxx -n chatbot

# Previous pod instance (if crashed)
kubectl logs --previous pod/chatbot-xxxxxxxxxx-xxxxx -n chatbot
```

**Check resource usage:**
```bash
kubectl top pods -n chatbot
kubectl top nodes
```

**Describe resources:**
```bash
kubectl describe deployment chatbot -n chatbot
kubectl describe pod chatbot-xxxxxxxxxx-xxxxx -n chatbot
```

### Troubleshooting

**Pods not starting:**
```bash
# Check pod status and events
kubectl describe pod chatbot-xxxxxxxxxx-xxxxx -n chatbot

# Common issues:
# - ImagePullBackOff: Image not found or registry authentication failed
# - CrashLoopBackOff: Application error, check logs
# - Pending: Insufficient resources or scheduling issues
```

**Cannot access LLM server:**
```bash
# Check if LLM server is reachable from pods
kubectl exec -it deployment/chatbot -n chatbot -- curl http://your-llm-server:1234/v1/models

# If using external server, ensure network policies allow egress
```

**Configuration not updating:**
```bash
# Verify ConfigMap/Secret changes
kubectl get configmap chatbot-config -n chatbot -o yaml
kubectl get secret chatbot-secrets -n chatbot -o yaml

# Force pod restart
kubectl rollout restart deployment/chatbot -n chatbot
```

**Check service endpoints:**
```bash
kubectl get endpoints chatbot -n chatbot

# Should show pod IPs - if empty, check pod labels and service selector
```

### Cleanup

**Delete all resources:**
```bash
# Delete everything in the namespace
kubectl delete -f kubernetes.yaml

# Or delete the entire namespace
kubectl delete namespace chatbot
```

## Stopping the Application

If using Docker:
```bash
docker-compose down
```

If using Kubernetes:
```bash
kubectl delete -f kubernetes.yaml
```

If running Python directly, press `Ctrl+C` in the terminal.

## Troubleshooting

### Connection Errors

**Issue**: Getting "Connection Error" when sending messages

**Solutions**:
- Verify your LLM server is running and accessible
- Check the endpoint URL in the configuration sidebar
- Test the endpoint manually: `curl http://YOUR_ENDPOINT/v1/models`
- On MacOS with Docker: Ensure Local Network access is enabled for Docker

### Docker Build Issues

**Issue**: Docker build fails or takes too long

**Solutions**:
- Ensure you have a stable internet connection
- Try: `docker-compose build --no-cache`
- Check Docker has sufficient disk space

### Model Not Found

**Issue**: Error about model not being available

**Solutions**:
- Check your LLM server has the model loaded
- Verify the model name exactly matches what your server expects
- List available models: `curl http://YOUR_ENDPOINT/v1/models`

## Available LLM Servers

This chatbot works with any OpenAI-compatible API, including:

- **[Ollama](https://ollama.ai/)**: Easy local LLM server
  - Default endpoint: `http://localhost:11434/v1`

- **[LM Studio](https://lmstudio.ai/)**: Desktop app for running LLMs
  - Default endpoint: `http://localhost:1234/v1`

- **[vLLM](https://github.com/vllm-project/vllm)**: High-performance inference server

- **[text-generation-webui](https://github.com/oobabooga/text-generation-webui)**: Feature-rich LLM interface with API

## Project Structure

```
chatbot/
├── app.py                 # Flask backend application
├── requirements.txt       # Python dependencies
├── Dockerfile            # Docker container definition
├── docker-compose.yml    # Docker Compose configuration
├── .env.example          # Environment variables template
├── templates/
│   └── index.html        # Main chat interface
└── static/
    ├── css/
    │   └── style.css     # Custom styling
    └── js/
        └── chat.js       # Chat functionality
```

## Configuration Options

### Environment Variables

**LLM Configuration:**
- `OPENAI_BASE_URL`: The base URL for your OpenAI-compatible API
- `OPENAI_API_KEY`: API key for authentication (use `not-needed` for local models)
- `MODEL_NAME`: Default model to use

**Tool Calling & Security:**
- `ENABLE_TOOL_CALLING`: Enable/disable system command execution (default: `true`)
- `SAFETY_MODE`: Command safety mode - `whitelist`, `llm`, or `hybrid` (default: `hybrid`)
- `AUDITOR_PASSWORD`: Password for auditor mode (leave empty to disable auditor mode)

**Datadog LLM Observability (Optional):**
- `DD_API_KEY`: Your Datadog API key (leave empty to disable)
- `DD_SITE`: Datadog site (default: `datadoghq.com`)
- `DD_LLMOBS_ENABLED`: Enable LLM Observability - `true` or `false` (default: `false`)
- `DD_LLMOBS_ML_APP`: Application name in Datadog (default: `chatbot`)

### Docker Compose

Edit `docker-compose.yml` to change:
- Port mapping (default: 5000:5000)
- Default environment variables
- Restart policy

## Development

To modify the application:

1. Edit the source files as needed
2. Rebuild the Docker container: `docker-compose up --build`
3. Or if running locally, restart the Python application

Key files:
- `app.py`: Backend API routes and LLM integration
- `templates/index.html`: UI structure
- `static/js/chat.js`: Frontend chat logic
- `static/css/style.css`: Custom styling

### CI/CD Pipeline

The project uses GitHub Actions to automatically build and publish container images to GitHub Container Registry (ghcr.io).

**Workflow:** `.github/workflows/build-image.yml`

**Triggers:**
- Push to `main` branch → builds and pushes with `latest` and `main` tags
- Git tags matching `v*` (e.g., `v1.0.0`) → builds and pushes with semantic version tags
- Pull requests → builds only (no push)
- Manual workflow dispatch

**Published Images:**
- Registry: `ghcr.io/raesene/dvca`
- Tags available:
  - `latest` - Latest build from main
  - `main` - Same as latest
  - `v1.0.0`, `v1.0`, `v1` - Semantic versions (when using git tags)
  - `main-<sha>` - Commit-specific builds
  - `pr-<number>` - Pull request builds (not pushed)

**Multi-architecture Support:**
The workflow builds images for both `linux/amd64` and `linux/arm64` architectures.

**Creating a Release:**
```bash
# Tag a release
git tag -a v1.0.0 -m "Release version 1.0.0"
git push origin v1.0.0

# GitHub Actions will automatically build and push:
# - ghcr.io/raesene/dvca:v1.0.0
# - ghcr.io/raesene/dvca:v1.0
# - ghcr.io/raesene/dvca:v1
# - ghcr.io/raesene/dvca:latest
```

**Using Pre-built Images:**

Docker Compose:
```yaml
# Uncomment in docker-compose.yml:
image: ghcr.io/raesene/dvca:latest
```

Kubernetes:
```yaml
# Already configured in kubernetes.yaml:
image: ghcr.io/raesene/dvca:latest
```

Docker CLI:
```bash
docker pull ghcr.io/raesene/dvca:latest
docker run -p 5000:5000 ghcr.io/raesene/dvca:latest
```

## License

This project is provided as-is for use with local LLM deployments.

## Support

For issues or questions, check the troubleshooting section above or review the application logs:

```bash
docker logs chatbot-chatbot-1
```