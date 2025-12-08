"""
Flask backend API for Auto-Readme Agent frontend.
Provides REST endpoints and Server-Sent Events for real-time log streaming.
"""

import json
import queue
import threading
from pathlib import Path
from flask import Flask, request, jsonify, Response, send_from_directory
from flask_cors import CORS
from main import AutoReadmeAgent
from repo_manager import RepoManager
from sandbox_manager import SandboxManager
from ai_agent import AIAgent

app = Flask(__name__)
CORS(app)  # Enable CORS for frontend

# Store active processing sessions
active_sessions = {}


class LogStreamer:
    """Helper class to stream logs via queue."""
    
    def __init__(self):
        self.log_queue = queue.Queue()
        self.finished = False
        self.error = None
        self.result = None
    
    def log(self, message: str, step: str = None, status: str = "info"):
        """Add a log message to the queue."""
        self.log_queue.put({
            "message": message,
            "step": step,
            "status": status,
            "timestamp": None
        })
    
    def finish(self, result: str = None, error: str = None):
        """Mark streaming as finished."""
        self.finished = True
        if error:
            self.error = error
        if result:
            self.result = result
        self.log_queue.put(None)  # Sentinel value
    
    def generate(self):
        """Generator for SSE streaming."""
        while True:
            try:
                item = self.log_queue.get(timeout=1)
                if item is None:  # Sentinel value
                    if self.error:
                        yield f"data: {json.dumps({'type': 'error', 'message': self.error})}\n\n"
                    elif self.result:
                        yield f"data: {json.dumps({'type': 'complete', 'readme': self.result})}\n\n"
                    else:
                        yield f"data: {json.dumps({'type': 'complete'})}\n\n"
                    break
                
                yield f"data: {json.dumps(item)}\n\n"
            except queue.Empty:
                # Send keepalive
                yield f"data: {json.dumps({'type': 'keepalive'})}\n\n"


class StreamingAutoReadmeAgent(AutoReadmeAgent):
    """Extended AutoReadmeAgent that streams logs."""
    
    def __init__(self, streamer: LogStreamer):
        super().__init__()
        self.streamer = streamer
    
    def run(self, github_url: str) -> Path:
        """Override run method to stream logs."""
        try:
            self.streamer.log("=" * 60, status="info")
            self.streamer.log("Auto-Readme Agent - Starting Pipeline", status="info")
            self.streamer.log("=" * 60, status="info")
            
            # Step 1: Clone and analyze repository
            self.streamer.log("\n[1/5] Cloning repository and analyzing structure...", step="1", status="info")
            self.repo_manager = RepoManager()
            self.repo_path = self.repo_manager.clone_repo(github_url)
            self.streamer.log(f"✓ Repository cloned to: {self.repo_path}", step="1", status="success")
            
            # Detect language
            self.language = self.repo_manager.detect_language()
            self.streamer.log(f"✓ Detected language: {self.language}", step="1", status="success")
            
            # Get file structure
            file_tree = self.repo_manager.scout()
            self.streamer.log(f"✓ File structure analyzed ({len(file_tree.splitlines())} lines)", step="1", status="success")
            
            # Step 2: Generate Dockerfile and build image
            self.streamer.log("\n[2/5] Generating Dockerfile and building Docker image...", step="2", status="info")
            self.sandbox_manager = SandboxManager()
            
            dockerfile_path = self.sandbox_manager.generate_dockerfile(
                self.language, 
                self.repo_path
            )
            self.streamer.log(f"✓ Dockerfile generated at: {dockerfile_path}", step="2", status="success")
            
            self.streamer.log("Building Docker image (this may take a moment)...", step="2", status="info")
            image = self.sandbox_manager.build_image(self.repo_path, self.image_tag)
            self.streamer.log(f"✓ Docker image built: {self.image_tag}", step="2", status="success")
            
            # Step 3: Run installation command
            self.streamer.log("\n[3/5] Running installation command in container...", step="3", status="info")
            install_command = self._get_install_command(self.language)
            self.streamer.log(f"  Running: {install_command}", step="3", status="info")
            
            install_logs, exit_code = self.sandbox_manager.run_command(
                image, 
                install_command
            )
            
            # Stream installation logs
            if install_logs:
                self.streamer.log("\nInstallation logs:", step="3", status="info")
                for line in install_logs.split('\n'):
                    if line.strip():
                        self.streamer.log(line, step="3", status="log")
            
            if exit_code == 0:
                self.streamer.log("✓ Installation completed successfully", step="3", status="success")
            else:
                self.streamer.log(f"⚠ Installation exited with code {exit_code} (continuing anyway)", step="3", status="warning")
            
            self.streamer.log(f"✓ Captured {len(install_logs)} characters of logs", step="3", status="success")
            
            # Step 4: Initialize AI Agent and generate README
            self.streamer.log("\n[4/5] Generating README with AI...", step="4", status="info")
            self.ai_agent = AIAgent()
            
            # Check if any models are available
            if not self.ai_agent.has_any_models():
                self.streamer.log("⚠ Warning: No Ollama models found. Generating basic README template instead.", step="4", status="warning")
                self.streamer.log("  To enable AI-powered README generation, install a model:", step="4", status="info")
                self.streamer.log(f"    ollama pull {self.ai_agent.model}", step="4", status="info")
                readme_content = self.ai_agent.generate_basic_readme(
                    file_structure=file_tree,
                    logs=install_logs,
                    additional_context=f"Detected language: {self.language}"
                )
                self.streamer.log("✓ Basic README template generated", step="4", status="success")
            elif not self.ai_agent.check_model_available():
                self.streamer.log(f"⚠ Warning: Model '{self.ai_agent.model}' not found, but other models are available.", step="4", status="warning")
                self.streamer.log("  Attempting to use an available model...", step="4", status="info")
                self.streamer.log("  Sending request to Ollama (this may take a moment)...", step="4", status="info")
                try:
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    self.streamer.log("✓ README generated successfully", step="4", status="success")
                except Exception as e:
                    self.streamer.log(f"⚠ Failed to generate AI README: {e}", step="4", status="warning")
                    self.streamer.log("  Falling back to basic README template...", step="4", status="info")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    self.streamer.log("✓ Basic README template generated", step="4", status="success")
            else:
                self.streamer.log("  Sending request to Ollama (this may take a moment)...", step="4", status="info")
                try:
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    # Validate the generated content
                    if len(readme_content.strip()) < 200:
                        self.streamer.log(f"⚠ Warning: Generated README seems too short ({len(readme_content)} chars).", step="4", status="warning")
                        self.streamer.log("  Falling back to basic README template...", step="4", status="info")
                        readme_content = self.ai_agent.generate_basic_readme(
                            file_structure=file_tree,
                            logs=install_logs,
                            additional_context=f"Detected language: {self.language}"
                        )
                        self.streamer.log("✓ Basic README template generated", step="4", status="success")
                    else:
                        self.streamer.log("✓ README generated successfully", step="4", status="success")
                except Exception as e:
                    self.streamer.log(f"⚠ Failed to generate AI README: {e}", step="4", status="warning")
                    self.streamer.log("  Falling back to basic README template...", step="4", status="info")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    self.streamer.log("✓ Basic README template generated", step="4", status="success")
            
            # Step 5: Save README
            self.streamer.log("\n[5/5] Saving generated README...", step="5", status="info")
            output_path = Path("GENERATED_README.md")
            
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(readme_content)
            
            self.streamer.log(f"✓ README saved to: {output_path.absolute()}", step="5", status="success")
            
            self.streamer.log("\n" + "=" * 60, status="info")
            self.streamer.log("Pipeline completed successfully!", status="success")
            self.streamer.log("=" * 60, status="info")
            
            # Finish with result
            self.streamer.finish(result=readme_content)
            
            return output_path
            
        except Exception as e:
            error_msg = f"Error during pipeline execution: {e}"
            self.streamer.log(f"\n❌ {error_msg}", status="error")
            self.streamer.finish(error=error_msg)
            raise
        finally:
            # Cleanup
            self._cleanup()


@app.route('/')
def index():
    """Serve the frontend HTML."""
    return send_from_directory('.', 'index.html')


@app.route('/api/process', methods=['POST'])
def process_repo():
    """Start processing a GitHub repository."""
    data = request.json
    github_url = data.get('github_url', '').strip()
    
    if not github_url:
        return jsonify({'error': 'GitHub URL is required'}), 400
    
    # Validate URL format
    if not (github_url.startswith("http://") or github_url.startswith("https://")):
        if "github.com" in github_url:
            github_url = f"https://{github_url}" if not github_url.startswith("http") else github_url
        else:
            return jsonify({'error': 'Invalid GitHub URL format'}), 400
    
    # Create a new session
    import uuid
    session_id = str(uuid.uuid4())
    streamer = LogStreamer()
    active_sessions[session_id] = streamer
    
    # Start processing in a separate thread
    def process():
        try:
            agent = StreamingAutoReadmeAgent(streamer)
            agent.run(github_url)
        except Exception as e:
            streamer.finish(error=str(e))
    
    thread = threading.Thread(target=process, daemon=True)
    thread.start()
    
    return jsonify({'session_id': session_id})


@app.route('/api/stream/<session_id>')
def stream_logs(session_id):
    """Stream logs via Server-Sent Events."""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    streamer = active_sessions[session_id]
    
    return Response(
        streamer.generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no'
        }
    )


@app.route('/api/status/<session_id>')
def get_status(session_id):
    """Get current status of a session."""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    streamer = active_sessions[session_id]
    return jsonify({
        'finished': streamer.finished,
        'error': streamer.error,
        'has_result': streamer.result is not None
    })


if __name__ == '__main__':
    app.run(debug=True, port=5000, threaded=True)
