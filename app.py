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
            self.streamer.log("\n[1/7] Cloning repository and analyzing structure...", step="1", status="info")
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
            self.streamer.log("\n[2/7] Generating Dockerfile and building Docker image...", step="2", status="info")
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
            self.streamer.log("\n[3/7] Running installation command in container...", step="3", status="info")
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
            
            # Step 4: Run application and understand its behavior
            self.streamer.log("\n[4/7] Running application and analyzing runtime behavior...", step="4", status="info")
            app_type = self.sandbox_manager.detect_application_type(self.repo_path)
            self.streamer.log(f"  Detected application type: {app_type}", step="4", status="info")
            
            runtime_logs = ""
            runtime_info = {}
            ports = None
            
            if app_type == "web_server":
                # Detect ports and run with port mapping
                ports = self.sandbox_manager.get_application_ports(self.repo_path, self.language)
                if ports:
                    self.streamer.log(f"  Detected ports: {list(ports.values())}", step="4", status="info")
                    self.streamer.log("  Starting application and testing endpoints...", step="4", status="info")
                    runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                        image,
                        ports=ports,
                        timeout=30
                    )
                    self.streamer.log(f"✓ Application ran for {runtime_info.get('runtime_duration', 0):.1f} seconds", step="4", status="success")
                    if runtime_info.get('http_responses'):
                        self.streamer.log(f"✓ Tested {len(runtime_info['http_responses'])} HTTP endpoints", step="4", status="success")
                        for url, response in list(runtime_info['http_responses'].items())[:3]:
                            self.streamer.log(f"  - {url}: {response.get('status_code', 'N/A')}", step="4", status="log")
                else:
                    self.streamer.log("  ⚠ Could not detect ports, running without port mapping...", step="4", status="warning")
                    runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                        image,
                        timeout=15
                    )
            else:
                # For CLI or unknown types, just run and capture output
                self.streamer.log("  Running application to capture behavior...", step="4", status="info")
                runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                    image,
                    timeout=15
                )
            
            self.streamer.log(f"✓ Captured {len(runtime_logs)} characters of runtime logs", step="4", status="success")
            if runtime_info.get('interactions'):
                self.streamer.log(f"✓ Performed {len(runtime_info['interactions'])} interactions", step="4", status="success")
            
            # Step 5: AI analyzes codebase and interacts as a user would
            self.streamer.log("\n[5/7] AI analyzing codebase and planning user interactions...", step="5", status="info")
            self.ai_agent = AIAgent()
            
            # Get code samples for AI analysis
            code_samples = self.repo_manager.get_code_samples(max_chars=5000)
            self.streamer.log(f"  Extracted {len(code_samples)} characters of code samples", step="5", status="info")
            
            # Determine base URL for web servers
            base_url = None
            if app_type == "web_server" and ports:
                for container_port, host_port in ports.items():
                    base_url = f"http://localhost:{host_port}"
                    break
            
            # Plan interactions
            self.streamer.log("  AI analyzing application and planning interactions...", step="5", status="info")
            interaction_plan = {}
            user_interaction_results = {}
            flow_analysis = {}
            
            if self.ai_agent.has_any_models():
                try:
                    interaction_plan = self.ai_agent.plan_user_interactions(
                        file_structure=file_tree,
                        code_samples=code_samples,
                        app_type=app_type,
                        runtime_info=runtime_info,
                        base_url=base_url
                    )
                    
                    if interaction_plan.get("app_understanding"):
                        self.streamer.log(f"  AI Understanding: {interaction_plan['app_understanding'][:100]}...", step="5", status="info")
                    
                    if interaction_plan.get("interactions"):
                        self.streamer.log(f"  Planned {len(interaction_plan['interactions'])} user interactions", step="5", status="info")
                        
                        # Log planned interactions
                        for i, planned_interaction in enumerate(interaction_plan['interactions'][:10], 1):
                            interaction_type = planned_interaction.get("type", "unknown")
                            endpoint = planned_interaction.get("endpoint", "")
                            description = planned_interaction.get("description", "")
                            self.streamer.log(f"    [{i}] {interaction_type}: {endpoint} - {description}", step="5", status="info")
                        if len(interaction_plan['interactions']) > 10:
                            self.streamer.log(f"    ... and {len(interaction_plan['interactions']) - 10} more interactions", step="5", status="info")
                        
                        # Run application in background for interactions
                        interaction_container = None
                        if app_type == "web_server" and ports:
                            self.streamer.log("  Starting application for interaction testing...", step="5", status="info")
                            interaction_container = self.sandbox_manager.run_application_background(
                                image,
                                ports=ports
                            )
                            # Update base_url to use mapped ports
                            for container_port, host_port in ports.items():
                                base_url = f"http://localhost:{host_port}"
                                break
                        
                        # Execute the interactions
                        self.streamer.log("  Executing AI-planned interactions...", step="5", status="info")
                        user_interaction_results = self.ai_agent.execute_interaction_plan(
                            interaction_plan=interaction_plan,
                            base_url=base_url,
                            ports=ports,
                            container=interaction_container
                        )
                        
                        if user_interaction_results.get("interactions_performed"):
                            successful = user_interaction_results.get("successful", 0)
                            failed = user_interaction_results.get("failed", 0)
                            self.streamer.log(f"✓ Executed {successful + failed} interactions ({successful} successful, {failed} failed)", step="5", status="success")
                            
                            # Log failed interactions with details
                            if failed > 0:
                                self.streamer.log("  Failed interactions:", step="5", status="warning")
                                failed_count = 0
                                for interaction in user_interaction_results['interactions_performed']:
                                    # Check if interaction failed: success is False, or has error, or has status_code >= 400
                                    success = interaction.get('success')
                                    has_error = bool(interaction.get('error'))
                                    status_code = interaction.get('status_code')
                                    is_failed = (
                                        success is False or
                                        has_error or
                                        (status_code and status_code >= 400)
                                    )
                                    
                                    if is_failed:
                                        failed_count += 1
                                        endpoint = interaction.get('endpoint', interaction.get('command', 'N/A'))
                                        description = interaction.get('description', '')
                                        error = interaction.get('error', '')
                                        
                                        if error:
                                            self.streamer.log(f"    [{failed_count}] ✗ {description or endpoint}: {error}", step="5", status="warning")
                                        elif status_code:
                                            self.streamer.log(f"    [{failed_count}] ✗ {description or endpoint}: HTTP {status_code}", step="5", status="warning")
                                        else:
                                            self.streamer.log(f"    [{failed_count}] ✗ {description or endpoint}: Failed", step="5", status="warning")
                            
                            if user_interaction_results.get("discoveries"):
                                self.streamer.log(f"✓ Discovered {len(user_interaction_results['discoveries'])} features", step="5", status="success")
                    else:
                        self.streamer.log("  ⚠ No interactions planned by AI", step="5", status="warning")
                    
                    # Perform comprehensive flow analysis
                    self.streamer.log("\n  Performing comprehensive application flow analysis...", step="5", status="info")
                    try:
                        combined_logs_temp = f"=== Installation Logs ===\n{install_logs}\n\n=== Runtime Logs ===\n{runtime_logs}"
                        flow_analysis = self.ai_agent.analyze_application_flow(
                            file_structure=file_tree,
                            code_samples=code_samples,
                            runtime_info=runtime_info,
                            user_interaction_results=user_interaction_results,
                            interaction_plan=interaction_plan,
                            logs=combined_logs_temp,
                            app_type=app_type
                        )
                        
                        # Display analysis results
                        self.streamer.log("\n" + "=" * 60, step="5", status="info")
                        self.streamer.log("📊 COMPREHENSIVE APPLICATION ANALYSIS", step="5", status="info")
                        self.streamer.log("=" * 60, step="5", status="info")
                        
                        if flow_analysis.get("overall_flow"):
                            self.streamer.log("\n🔍 Overall Application Flow:", step="5", status="info")
                            self.streamer.log("-" * 60, step="5", status="info")
                            # Split long text into multiple log entries
                            flow_text = flow_analysis["overall_flow"]
                            for line in flow_text.split('\n'):
                                if line.strip():
                                    self.streamer.log(line, step="5", status="info")
                        
                        if flow_analysis.get("working_features"):
                            self.streamer.log("\n✅ Working Features:", step="5", status="success")
                            self.streamer.log("-" * 60, step="5", status="info")
                            for feature in flow_analysis["working_features"]:
                                self.streamer.log(f"  ✓ {feature}", step="5", status="success")
                        
                        if flow_analysis.get("broken_features"):
                            self.streamer.log("\n❌ Broken Features:", step="5", status="warning")
                            self.streamer.log("-" * 60, step="5", status="info")
                            for feature in flow_analysis["broken_features"]:
                                self.streamer.log(f"  ✗ {feature}", step="5", status="warning")
                        
                        if flow_analysis.get("root_causes"):
                            self.streamer.log("\n🔎 Root Cause Analysis:", step="5", status="info")
                            self.streamer.log("-" * 60, step="5", status="info")
                            for i, cause in enumerate(flow_analysis["root_causes"], 1):
                                self.streamer.log(f"\n  [{i}] Issue: {cause.get('issue', 'Unknown')}", step="5", status="warning")
                                if cause.get('symptoms'):
                                    self.streamer.log(f"      Symptoms: {', '.join(cause['symptoms'])}", step="5", status="info")
                                if cause.get('likely_cause'):
                                    self.streamer.log(f"      Likely Cause: {cause['likely_cause']}", step="5", status="info")
                                if cause.get('evidence'):
                                    evidence = cause['evidence'][:150]
                                    self.streamer.log(f"      Evidence: {evidence}", step="5", status="log")
                        
                        if flow_analysis.get("suggested_improvements"):
                            self.streamer.log("\n💡 Suggested Improvements:", step="5", status="info")
                            self.streamer.log("-" * 60, step="5", status="info")
                            # Sort by priority
                            priority_order = {"high": 0, "medium": 1, "low": 2}
                            sorted_improvements = sorted(
                                flow_analysis["suggested_improvements"],
                                key=lambda x: priority_order.get(x.get("priority", "low"), 2)
                            )
                            for i, improvement in enumerate(sorted_improvements, 1):
                                priority = improvement.get("priority", "unknown").upper()
                                category = improvement.get("category", "general")
                                self.streamer.log(f"\n  [{i}] [{priority}] {improvement.get('issue', 'Unknown issue')}", step="5", status="info")
                                self.streamer.log(f"      Category: {category}", step="5", status="info")
                                if improvement.get('solution'):
                                    self.streamer.log(f"      Solution: {improvement['solution']}", step="5", status="info")
                                if improvement.get('impact'):
                                    self.streamer.log(f"      Impact: {improvement['impact']}", step="5", status="info")
                        
                        if flow_analysis.get("architecture_notes"):
                            self.streamer.log("\n📝 Architecture Notes:", step="5", status="info")
                            self.streamer.log("-" * 60, step="5", status="info")
                            for note in flow_analysis["architecture_notes"]:
                                self.streamer.log(f"  • {note}", step="5", status="info")
                        
                        if flow_analysis.get("recommendations"):
                            self.streamer.log("\n🎯 Prioritized Recommendations:", step="5", status="info")
                            self.streamer.log("-" * 60, step="5", status="info")
                            for i, rec in enumerate(flow_analysis["recommendations"], 1):
                                self.streamer.log(f"  {i}. {rec}", step="5", status="info")
                        
                        self.streamer.log("\n" + "=" * 60, step="5", status="info")
                        self.streamer.log("✓ Comprehensive analysis completed", step="5", status="success")
                        self.streamer.log("=" * 60 + "\n", step="5", status="info")
                        
                    except Exception as e:
                        self.streamer.log(f"  ⚠ Failed to perform comprehensive analysis: {e}", step="5", status="warning")
                        flow_analysis = {}
                except Exception as e:
                    self.streamer.log(f"  ⚠ Failed to plan/execute AI interactions: {e}", step="5", status="warning")
                    interaction_plan = {}
                    user_interaction_results = {}
            else:
                self.streamer.log("  ⚠ No AI model available for interaction planning", step="5", status="warning")
            
            # Step 6: Generate README with all collected information
            self.streamer.log("\n[6/7] Generating README with AI...", step="6", status="info")
            
            # Prepare runtime context for AI (including user interaction results)
            runtime_context = f"Detected language: {self.language}\n"
            runtime_context += f"Application type: {app_type}\n"
            if runtime_info:
                runtime_context += f"Runtime duration: {runtime_info.get('runtime_duration', 0):.1f}s\n"
                if runtime_info.get('http_responses'):
                    runtime_context += f"HTTP endpoints tested: {len(runtime_info['http_responses'])}\n"
                    for url, response in list(runtime_info['http_responses'].items())[:5]:
                        runtime_context += f"  - {url}: Status {response.get('status_code')}, Content-Type: {response.get('content_type', 'N/A')}\n"
                if runtime_info.get('interactions'):
                    runtime_context += f"Initial interactions performed:\n"
                    for interaction in runtime_info['interactions'][:10]:
                        runtime_context += f"  - {interaction}\n"
            
            # Add AI user interaction results
            if interaction_plan.get("app_understanding"):
                runtime_context += f"\nAI Application Understanding: {interaction_plan['app_understanding']}\n"
            if interaction_plan.get("key_features"):
                runtime_context += f"Key Features Identified: {', '.join(interaction_plan['key_features'][:10])}\n"
            
            # Add comprehensive flow analysis to context
            if 'flow_analysis' in locals() and flow_analysis:
                runtime_context += "\n## Comprehensive Application Flow Analysis:\n\n"
                if flow_analysis.get("overall_flow"):
                    runtime_context += f"**Overall Flow:** {flow_analysis['overall_flow']}\n\n"
                if flow_analysis.get("working_features"):
                    runtime_context += f"**Working Features ({len(flow_analysis['working_features'])}):**\n"
                    for feature in flow_analysis["working_features"][:10]:
                        runtime_context += f"  ✓ {feature}\n"
                    runtime_context += "\n"
                if flow_analysis.get("broken_features"):
                    runtime_context += f"**Broken Features ({len(flow_analysis['broken_features'])}):**\n"
                    for feature in flow_analysis["broken_features"][:10]:
                        runtime_context += f"  ✗ {feature}\n"
                    runtime_context += "\n"
                if flow_analysis.get("root_causes"):
                    runtime_context += f"**Root Causes Identified ({len(flow_analysis['root_causes'])}):**\n"
                    for cause in flow_analysis["root_causes"][:5]:
                        runtime_context += f"  - {cause.get('issue', 'Unknown')}: {cause.get('likely_cause', 'N/A')}\n"
                    runtime_context += "\n"
                if flow_analysis.get("suggested_improvements"):
                    runtime_context += f"**Suggested Improvements ({len(flow_analysis['suggested_improvements'])}):**\n"
                    for improvement in flow_analysis["suggested_improvements"][:10]:
                        priority = improvement.get("priority", "unknown").upper()
                        runtime_context += f"  [{priority}] {improvement.get('issue', 'Unknown')}\n"
                        if improvement.get('solution'):
                            runtime_context += f"    Solution: {improvement['solution'][:150]}\n"
                    runtime_context += "\n"
                if flow_analysis.get("recommendations"):
                    runtime_context += "**Prioritized Recommendations:**\n"
                    for rec in flow_analysis["recommendations"][:10]:
                        runtime_context += f"  - {rec}\n"
                    runtime_context += "\n"
            
            # Add planned interactions to context
            if interaction_plan.get("interactions"):
                runtime_context += f"\nPlanned Interactions ({len(interaction_plan['interactions'])}):\n"
                for i, planned_interaction in enumerate(interaction_plan['interactions'][:15], 1):
                    interaction_type = planned_interaction.get("type", "unknown")
                    endpoint = planned_interaction.get("endpoint", "")
                    description = planned_interaction.get("description", "")
                    runtime_context += f"  [{i}] {interaction_type}: {endpoint} - {description}\n"
            
            if user_interaction_results.get("interactions_performed"):
                runtime_context += f"\nUser Interactions Executed: {len(user_interaction_results['interactions_performed'])}\n"
                runtime_context += f"Successful: {user_interaction_results.get('successful', 0)}, Failed: {user_interaction_results.get('failed', 0)}\n"
                
                # Log successful interactions
                successful_interactions = [i for i in user_interaction_results['interactions_performed'] if i.get('success')]
                if successful_interactions:
                    runtime_context += "\nSuccessful Interactions:\n"
                    for interaction in successful_interactions[:10]:
                        description = interaction.get('description', interaction.get('endpoint', ''))
                        endpoint = interaction.get('endpoint', '')
                        status_code = interaction.get('status_code', '')
                        if status_code:
                            runtime_context += f"  ✓ {description}: {endpoint} (Status: {status_code})\n"
                        else:
                            runtime_context += f"  ✓ {description}: {endpoint}\n"
                
                # Log failed interactions with details
                failed_interactions = [i for i in user_interaction_results['interactions_performed'] if not i.get('success', True)]
                if failed_interactions:
                    runtime_context += "\nFailed Interactions:\n"
                    for interaction in failed_interactions[:10]:
                        endpoint = interaction.get('endpoint', interaction.get('command', 'N/A'))
                        description = interaction.get('description', '')
                        error = interaction.get('error', '')
                        status_code = interaction.get('status_code', '')
                        
                        if error:
                            runtime_context += f"  ✗ {description or endpoint}: Error - {error}\n"
                        elif status_code:
                            runtime_context += f"  ✗ {description or endpoint}: HTTP {status_code}\n"
                        else:
                            runtime_context += f"  ✗ {description or endpoint}: Failed\n"
            if user_interaction_results.get("discoveries"):
                runtime_context += f"\nDiscoveries:\n"
                for discovery in user_interaction_results['discoveries'][:10]:
                    runtime_context += f"  - {discovery}\n"
            
            # Combine logs (define early if not already defined)
            if 'combined_logs' not in locals():
                combined_logs = f"=== Installation Logs ===\n{install_logs}\n\n=== Runtime Logs ===\n{runtime_logs}"
            
            # Check if any models are available
            if not self.ai_agent.has_any_models():
                self.streamer.log("⚠ Warning: No Ollama models found. Generating basic README template instead.", step="5", status="warning")
                self.streamer.log("  To enable AI-powered README generation, install a model:", step="5", status="info")
                self.streamer.log(f"    ollama pull {self.ai_agent.model}", step="5", status="info")
                readme_content = self.ai_agent.generate_basic_readme(
                    file_structure=file_tree,
                    logs=combined_logs,
                    additional_context=runtime_context
                )
                self.streamer.log("✓ Basic README template generated", step="5", status="success")
            elif not self.ai_agent.check_model_available():
                self.streamer.log(f"⚠ Warning: Model '{self.ai_agent.model}' not found, but other models are available.", step="5", status="warning")
                self.streamer.log("  Attempting to use an available model...", step="5", status="info")
                self.streamer.log("  Sending request to Ollama (this may take a moment)...", step="5", status="info")
                try:
                    # Include flow analysis in runtime_info
                    runtime_info_with_analysis = {**runtime_info, "user_interactions": user_interaction_results, "interaction_plan": interaction_plan}
                    if 'flow_analysis' in locals() and flow_analysis:
                        runtime_info_with_analysis['flow_analysis'] = flow_analysis
                    
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context,
                        runtime_info=runtime_info_with_analysis
                    )
                    self.streamer.log("✓ README generated successfully", step="5", status="success")
                except Exception as e:
                    self.streamer.log(f"⚠ Failed to generate AI README: {e}", step="5", status="warning")
                    self.streamer.log("  Falling back to basic README template...", step="5", status="info")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context
                    )
                    self.streamer.log("✓ Basic README template generated", step="5", status="success")
            else:
                self.streamer.log("  Sending request to Ollama (this may take a moment)...", step="5", status="info")
                try:
                    # Include flow analysis in runtime_info
                    runtime_info_with_analysis = {**runtime_info, "user_interactions": user_interaction_results, "interaction_plan": interaction_plan}
                    if 'flow_analysis' in locals() and flow_analysis:
                        runtime_info_with_analysis['flow_analysis'] = flow_analysis
                    
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context,
                        runtime_info=runtime_info_with_analysis
                    )
                    # Validate the generated content
                    if len(readme_content.strip()) < 200:
                        self.streamer.log(f"⚠ Warning: Generated README seems too short ({len(readme_content)} chars).", step="5", status="warning")
                        self.streamer.log("  Falling back to basic README template...", step="5", status="info")
                        readme_content = self.ai_agent.generate_basic_readme(
                            file_structure=file_tree,
                            logs=combined_logs,
                            additional_context=runtime_context
                        )
                        self.streamer.log("✓ Basic README template generated", step="5", status="success")
                    else:
                        self.streamer.log("✓ README generated successfully", step="5", status="success")
                except Exception as e:
                    self.streamer.log(f"⚠ Failed to generate AI README: {e}", step="5", status="warning")
                    self.streamer.log("  Falling back to basic README template...", step="5", status="info")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context
                    )
                    self.streamer.log("✓ Basic README template generated", step="5", status="success")
            
            # Step 7: Save README
            self.streamer.log("\n[7/7] Saving generated README...", step="7", status="info")
            output_path = Path("GENERATED_README.md")
            
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(readme_content)
            
            self.streamer.log(f"✓ README saved to: {output_path.absolute()}", step="7", status="success")
            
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
