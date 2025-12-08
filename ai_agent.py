"""
Phase 3: The Intelligence (Ollama) Module
AIAgent class for interacting with local Ollama LLM to generate README files.
"""

import json
from typing import Optional, Dict, List, Any
import requests
from requests.exceptions import RequestException, ConnectionError, Timeout
from pathlib import Path


class AIAgent:
    """
    Manages interactions with local Ollama LLM instance.
    
    Handles:
    - README generation from code structure and execution logs
    - Communication with Ollama API
    - Prompt construction and response parsing
    """
    
    def __init__(
        self, 
        base_url: str = "http://localhost:11434",
        model: str = "deepseek-r1:latest"
    ):
        """
        Initialize AIAgent with Ollama connection settings.
        
        Args:
            base_url: Base URL for Ollama API (default: "http://localhost:11434")
            model: Model name to use (default: "deepseek-r1:latest")
            
        Raises:
            ConnectionError: If Ollama service is not accessible
        """
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.api_url = f"{self.base_url}/api/generate"
        
        # Test connection and check if Ollama is running (non-blocking)
        self._check_ollama_connection()
    
    def _raise_request_exception(self, e: RequestException) -> None:
        """
        Raise a RequestException with a helpful error message.
        
        Args:
            e: The original RequestException
        """
        if hasattr(e, 'response') and e.response is not None:
            if e.response.status_code == 404:
                error_msg = (
                    f"Model '{self.model}' not found or Ollama API endpoint not available. "
                    f"Status: {e.response.status_code}\n"
                    f"Please ensure Ollama is running and the model is available.\n"
                    f"Try running: ollama pull {self.model}"
                )
            elif e.response.status_code == 400:
                error_msg = (
                    f"Bad request to Ollama API. The model '{self.model}' might not be compatible.\n"
                    f"Error: {e}"
                )
            else:
                error_msg = f"Failed to generate README: {e} (Status: {e.response.status_code})"
        else:
            error_msg = f"Failed to generate README: {e}"
        raise RequestException(error_msg) from e
    
    def _check_ollama_connection(self) -> None:
        """
        Check Ollama connection and model availability.
        Prints warnings but doesn't raise exceptions to allow graceful degradation.
        """
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            
            # Check if the specified model is available
            models_data = response.json()
            available_models = [model.get("name", "") for model in models_data.get("models", [])]
            
            if not available_models:
                print(f"⚠ Warning: No models found in Ollama. You may need to pull a model first.")
                print(f"  Try running: ollama pull {self.model}")
            elif not any(self.model in name for name in available_models):
                print(f"⚠ Warning: Model '{self.model}' not found in available models.")
                print(f"  Available models: {', '.join(available_models[:5])}")
                if len(available_models) > 5:
                    print(f"  ... and {len(available_models) - 5} more")
                print(f"  Try running: ollama pull {self.model}")
                # Try to use the first available model as fallback
                if available_models:
                    fallback_model = available_models[0].split(':')[0]  # Get base name without tag
                    print(f"  Will try to use fallback model: {fallback_model}")
                    self.model = fallback_model
                    
        except requests.exceptions.ConnectionError:
            print(f"⚠ Warning: Cannot connect to Ollama at {self.base_url}.")
            print("  Please ensure Ollama is running. You can install it from https://ollama.ai")
            print("  The README generation step will fail if Ollama is not available.")
        except RequestException as e:
            if hasattr(e, 'response') and e.response is not None and e.response.status_code == 404:
                print(f"⚠ Warning: Ollama API endpoint not found at {self.base_url}.")
                print("  Please ensure Ollama is installed and running.")
            else:
                print(f"⚠ Warning: Error checking Ollama connection: {e}")
    
    def generate_readme(
        self, 
        file_structure: str, 
        logs: str,
        additional_context: Optional[str] = None,
        runtime_info: Optional[dict] = None
    ) -> str:
        """
        Generate a README.md file based on file structure, execution logs, and runtime behavior.
        
        Args:
            file_structure: String representation of the repository file tree
            logs: Execution logs from Docker container runs
            additional_context: Optional additional context (e.g., detected language)
            runtime_info: Optional dictionary containing runtime behavior information
            
        Returns:
            Generated README content as a string
            
        Raises:
            RequestException: If API request fails
            ValueError: If response is invalid
        """
        system_prompt = (
            "You are a technical writer. Write a README based on this code structure, "
            "execution logs, and runtime behavior analysis. Create a comprehensive, well-formatted README.md "
            "that includes: project description, installation instructions, usage examples, API endpoints (if applicable), "
            "and any relevant information from the execution logs and runtime testing. Use proper markdown formatting. "
            "If runtime information shows HTTP endpoints were tested, include details about the API or web interface."
        )
        
        # Construct user prompt
        user_prompt_parts = [
            "Please generate a README.md file for this project.\n\n",
            "## File Structure:\n",
            "```\n",
            file_structure,
            "\n```\n\n"
        ]
        
        if additional_context:
            user_prompt_parts.extend([
                "## Project Context:\n",
                additional_context,
                "\n\n"
            ])
        
        user_prompt_parts.extend([
            "## Execution Logs:\n",
            "```\n",
            logs if logs else "No execution logs available.",
            "\n```\n\n"
        ])
        
        # Add runtime information if available
        if runtime_info:
            user_prompt_parts.append("## Runtime Behavior Analysis:\n\n")
            
            if runtime_info.get('app_type'):
                user_prompt_parts.append(f"**Application Type:** {runtime_info['app_type']}\n\n")
            
            if runtime_info.get('runtime_duration'):
                user_prompt_parts.append(f"**Runtime Duration:** {runtime_info['runtime_duration']:.1f} seconds\n\n")
            
            if runtime_info.get('http_responses'):
                user_prompt_parts.append("**HTTP Endpoints Tested:**\n\n")
                for url, response in runtime_info['http_responses'].items():
                    status = response.get('status_code', 'N/A')
                    content_type = response.get('content_type', 'N/A')
                    content_preview = response.get('content_preview', '')[:200]
                    user_prompt_parts.append(f"- **{url}**\n")
                    user_prompt_parts.append(f"  - Status Code: {status}\n")
                    user_prompt_parts.append(f"  - Content-Type: {content_type}\n")
                    if content_preview:
                        user_prompt_parts.append(f"  - Content Preview: {content_preview[:150]}...\n")
                    user_prompt_parts.append("\n")
            
            if runtime_info.get('interactions'):
                user_prompt_parts.append("**Interactions Performed:**\n")
                for interaction in runtime_info['interactions'][:10]:
                    user_prompt_parts.append(f"- {interaction}\n")
                user_prompt_parts.append("\n")
            
            if runtime_info.get('ports_checked'):
                user_prompt_parts.append(f"**Ports Checked:** {', '.join(map(str, runtime_info['ports_checked']))}\n\n")
            
            # Add AI user interaction results
            if runtime_info.get('interaction_plan'):
                plan = runtime_info['interaction_plan']
                user_prompt_parts.append("## AI User Interaction Analysis:\n\n")
                
                if plan.get('app_understanding'):
                    user_prompt_parts.append(f"**Application Understanding:** {plan['app_understanding']}\n\n")
                
                if plan.get('key_features'):
                    user_prompt_parts.append("**Key Features Identified:**\n")
                    for feature in plan['key_features'][:15]:
                        user_prompt_parts.append(f"- {feature}\n")
                    user_prompt_parts.append("\n")
            
            # Add comprehensive flow analysis if available
            if runtime_info.get('flow_analysis'):
                flow_analysis = runtime_info['flow_analysis']
                user_prompt_parts.append("## Comprehensive Application Flow Analysis:\n\n")
                
                if flow_analysis.get('overall_flow'):
                    user_prompt_parts.append(f"**Overall Application Flow:**\n{flow_analysis['overall_flow']}\n\n")
                
                if flow_analysis.get('working_features'):
                    user_prompt_parts.append("**Working Features:**\n")
                    for feature in flow_analysis['working_features'][:15]:
                        user_prompt_parts.append(f"- ✓ {feature}\n")
                    user_prompt_parts.append("\n")
                
                if flow_analysis.get('broken_features'):
                    user_prompt_parts.append("**Broken Features:**\n")
                    for feature in flow_analysis['broken_features'][:15]:
                        user_prompt_parts.append(f"- ✗ {feature}\n")
                    user_prompt_parts.append("\n")
                
                if flow_analysis.get('root_causes'):
                    user_prompt_parts.append("**Root Cause Analysis:**\n")
                    for cause in flow_analysis['root_causes'][:10]:
                        user_prompt_parts.append(f"- **{cause.get('issue', 'Unknown')}:**\n")
                        if cause.get('likely_cause'):
                            user_prompt_parts.append(f"  - Likely Cause: {cause['likely_cause']}\n")
                        if cause.get('evidence'):
                            user_prompt_parts.append(f"  - Evidence: {cause['evidence'][:200]}\n")
                    user_prompt_parts.append("\n")
                
                if flow_analysis.get('suggested_improvements'):
                    user_prompt_parts.append("**Suggested Improvements:**\n")
                    for improvement in flow_analysis['suggested_improvements'][:15]:
                        priority = improvement.get('priority', 'unknown').upper()
                        user_prompt_parts.append(f"- [{priority}] {improvement.get('issue', 'Unknown')}\n")
                        if improvement.get('solution'):
                            user_prompt_parts.append(f"  - Solution: {improvement['solution'][:200]}\n")
                    user_prompt_parts.append("\n")
                
                if flow_analysis.get('recommendations'):
                    user_prompt_parts.append("**Prioritized Recommendations:**\n")
                    for rec in flow_analysis['recommendations'][:10]:
                        user_prompt_parts.append(f"- {rec}\n")
                    user_prompt_parts.append("\n")
            
            if runtime_info.get('user_interactions'):
                interactions = runtime_info['user_interactions']
                user_prompt_parts.append("## User Interactions Executed:\n\n")
                
                if interactions.get('interactions_performed'):
                    user_prompt_parts.append(f"**Total Interactions:** {len(interactions['interactions_performed'])}\n")
                    user_prompt_parts.append(f"**Successful:** {interactions.get('successful', 0)}\n")
                    user_prompt_parts.append(f"**Failed:** {interactions.get('failed', 0)}\n\n")
                    
                    user_prompt_parts.append("**Interaction Details:**\n\n")
                    for interaction in interactions['interactions_performed'][:15]:
                        if interaction.get('success'):
                            user_prompt_parts.append(f"✓ **{interaction.get('description', interaction.get('endpoint', 'Unknown'))}**\n")
                            user_prompt_parts.append(f"  - Endpoint: {interaction.get('endpoint', 'N/A')}\n")
                            user_prompt_parts.append(f"  - Status: {interaction.get('status_code', 'N/A')}\n")
                            if interaction.get('response_preview'):
                                preview = interaction['response_preview'][:200]
                                user_prompt_parts.append(f"  - Response Preview: {preview}...\n")
                            user_prompt_parts.append("\n")
                
                if interactions.get('discoveries'):
                    user_prompt_parts.append("**Key Discoveries:**\n")
                    for discovery in interactions['discoveries'][:10]:
                        user_prompt_parts.append(f"- {discovery}\n")
                    user_prompt_parts.append("\n")
        
        user_prompt_parts.extend([
            "Please generate a complete, comprehensive README.md file for this project. ",
            "Include sections for: project description, installation instructions, usage examples, ",
            "API documentation (if this is a web server/API), and any other relevant information. ",
            "Do NOT just repeat the installation commands from the logs. ",
            "Use the runtime behavior analysis AND the AI user interaction results to understand what the application actually does and how it works. ",
            "Include specific examples of how users can interact with the application based on the tested interactions. ",
            "Create a full, well-formatted markdown document starting with a title."
        ])
        
        user_prompt = "".join(user_prompt_parts)
        
        # Prepare request payload
        payload = {
            "model": self.model,
            "prompt": user_prompt,
            "system": system_prompt,
            "stream": False,  # Get complete response at once
            "options": {
                "temperature": 0.7,
                "top_p": 0.9
            }
        }
        
        # Try to generate with the current model
        original_model = self.model
        response = None
        last_exception = None
        
        # Try with longer timeout first (some models are slow)
        timeout_duration = 240  # 4 minutes for large prompts
        
        try:
            response = requests.post(
                self.api_url,
                json=payload,
                timeout=timeout_duration
            )
            response.raise_for_status()
        except Timeout:
            # On timeout, try to find a faster model or retry with reduced prompt
            last_exception = Timeout(f"Request to Ollama timed out after {timeout_duration}s. The model '{self.model}' might be too slow.")
            
            # Try to find a faster/smaller model as fallback
            try:
                models_response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                models_response.raise_for_status()
                models_data = models_response.json()
                available_models = [model.get("name", "") for model in models_data.get("models", [])]
                
                # Prefer smaller/faster models (common fast models)
                fast_models = ["deepseek-r1", "deepseek-v3.1", "llama3", "llama3.1", "llama3.2", "mistral", "phi3", "gemma"]
                fallback_model = None
                
                for fast_model in fast_models:
                    for available in available_models:
                        if fast_model in available.lower() and available != self.model:
                            fallback_model = available.split(':')[0]
                            break
                    if fallback_model:
                        break
                
                # If no fast model found, use first available that's different
                if not fallback_model and available_models:
                    for available in available_models:
                        candidate = available.split(':')[0]
                        if candidate != self.model:
                            fallback_model = candidate
                            break
                
                if fallback_model:
                    print(f"⚠ Timeout with '{original_model}'. Trying faster model: {fallback_model}")
                    self.model = fallback_model
                    payload["model"] = self.model
                    # Retry with fallback model and slightly reduced timeout
                    try:
                        response = requests.post(
                            self.api_url,
                            json=payload,
                            timeout=180  # Slightly shorter for retry
                        )
                        response.raise_for_status()
                    except (Timeout, RequestException) as retry_e:
                        last_exception = retry_e
                        raise RequestException(
                            f"Request to Ollama timed out even with fallback model '{fallback_model}'. "
                            "The prompt might be too large. Try using a smaller model or reducing the codebase size."
                        ) from retry_e
                else:
                    raise RequestException(
                        f"Request to Ollama timed out. The model '{self.model}' might be too slow "
                        "or the request is too large. Try using a faster model or reducing the codebase size."
                    )
            except Exception as fallback_e:
                raise RequestException(
                    f"Request to Ollama timed out. The model '{self.model}' might be too slow "
                    "or the request is too large."
                ) from last_exception
        except RequestException as e:
            last_exception = e
            # If 404, try to find an available model and retry
            if (hasattr(e, 'response') and e.response is not None and 
                e.response.status_code == 404):
                # Try to get available models and use the first one
                try:
                    models_response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                    models_response.raise_for_status()
                    models_data = models_response.json()
                    available_models = [model.get("name", "") for model in models_data.get("models", [])]
                    if available_models:
                        fallback_model = available_models[0].split(':')[0]
                        if fallback_model != self.model:
                            print(f"⚠ Model '{original_model}' not found. Trying fallback model: {fallback_model}")
                            self.model = fallback_model
                            payload["model"] = self.model
                            # Retry with fallback model
                            try:
                                response = requests.post(
                                    self.api_url,
                                    json=payload,
                                    timeout=180  # Longer timeout for retry
                                )
                                response.raise_for_status()
                            except RequestException as retry_e:
                                last_exception = retry_e
                                # Provide helpful error message before re-raising
                                self._raise_request_exception(retry_e)
                        else:
                            self._raise_request_exception(e)
                    else:
                        self._raise_request_exception(e)
                except Exception:
                    self._raise_request_exception(e)
            else:
                self._raise_request_exception(e)
        
        if response is None:
            raise last_exception if last_exception else RequestException("Failed to get response from Ollama")
        
        # Parse response
        try:
            result = response.json()
            
            # Check for different possible response formats
            if "response" in result:
                readme_content = result["response"].strip()
            elif "text" in result:
                readme_content = result["text"].strip()
            elif "content" in result:
                readme_content = result["content"].strip()
            else:
                # Try to find any text field
                possible_fields = ["message", "output", "generated_text", "completion"]
                readme_content = None
                for field in possible_fields:
                    if field in result:
                        readme_content = str(result[field]).strip()
                        break
                
                if readme_content is None:
                    raise ValueError(
                        f"Invalid response format from Ollama API. "
                        f"Expected 'response' field but got: {list(result.keys())}"
                    )
            
            if not readme_content or len(readme_content) == 0:
                raise ValueError("Empty response from Ollama API")
            
            # Debug: log the raw response length for troubleshooting
            raw_length = len(readme_content)
            
            # If the response is very short, it might be incomplete or extracted incorrectly
            if raw_length < 100:
                # Check if there's more content that wasn't extracted properly
                # Sometimes the response might be in a different format
                print(f"⚠ Warning: Response seems short ({raw_length} chars). Checking for alternative formats...")
                # Log a preview of what we got (first 200 chars)
                preview = readme_content[:200].replace('\n', '\\n')
                print(f"  Preview: {preview}...")
            
            # Try to extract README content if it's wrapped in code blocks
            # Look for markdown code blocks first (most specific)
            if "```markdown" in readme_content.lower():
                # Extract content between markdown code blocks
                start = readme_content.lower().find("```markdown") + len("```markdown")
                end = readme_content.find("```", start)
                if end != -1:
                    extracted = readme_content[start:end].strip()
                    if len(extracted) > len(readme_content) * 0.5:  # Only use if it's substantial
                        readme_content = extracted
            
            # If still wrapped in generic code blocks, extract it
            elif "```" in readme_content:
                # Count code blocks - if there are multiple, we want the largest one
                code_blocks = []
                start_idx = 0
                while True:
                    start = readme_content.find("```", start_idx)
                    if start == -1:
                        break
                    start += 3
                    # Skip language identifier if present
                    newline = readme_content.find("\n", start)
                    if newline != -1 and newline - start < 20:  # Language identifier
                        start = newline + 1
                    end = readme_content.find("```", start)
                    if end != -1:
                        code_blocks.append((start, end, end - start))
                        start_idx = end + 3
                    else:
                        break
                
                # Use the largest code block (likely the README content)
                if code_blocks:
                    largest = max(code_blocks, key=lambda x: x[2])
                    extracted = readme_content[largest[0]:largest[1]].strip()
                    # Only use if it's substantial and looks like a README
                    if len(extracted) > 200 or (len(extracted) > 100 and "#" in extracted):
                        readme_content = extracted
            
            # Clean up: remove any remaining code block markers at the start/end
            readme_content = readme_content.strip()
            if readme_content.startswith("```"):
                # Remove opening code block
                first_newline = readme_content.find("\n")
                if first_newline != -1:
                    readme_content = readme_content[first_newline + 1:].strip()
            if readme_content.endswith("```"):
                # Remove closing code block
                readme_content = readme_content[:-3].strip()
            
            # Final validation: ensure we have substantial content
            if len(readme_content) < 50:
                raise ValueError(
                    f"Generated README content is too short ({len(readme_content)} chars). "
                    "The AI model may not have generated a complete response."
                )
            
            # Ensure it starts with a heading if it doesn't already
            if not readme_content.startswith("#"):
                # Check if there's a heading somewhere in the first few lines
                first_lines = readme_content.split("\n")[:5]
                has_heading = any(line.strip().startswith("#") for line in first_lines)
                if not has_heading:
                    # Prepend a title if missing
                    readme_content = "# Project README\n\n" + readme_content
            
            return readme_content
            
        except (KeyError, json.JSONDecodeError) as e:
            raise ValueError(f"Invalid response from Ollama API: {e}")
    
    def check_model_available(self) -> bool:
        """
        Check if the specified model is available in Ollama.
        
        Returns:
            True if model is available, False otherwise
        """
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            models = response.json().get("models", [])
            model_names = [model.get("name", "") for model in models]
            return any(self.model in name for name in model_names)
        except RequestException:
            return False
    
    def has_any_models(self) -> bool:
        """
        Check if Ollama has any models available at all.
        
        Returns:
            True if at least one model is available, False otherwise
        """
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            models = response.json().get("models", [])
            return len(models) > 0
        except RequestException:
            return False
    
    def generate_basic_readme(
        self,
        file_structure: str,
        logs: str,
        additional_context: Optional[str] = None
    ) -> str:
        """
        Generate a basic README template when AI models are not available.
        
        Args:
            file_structure: String representation of the repository file tree
            logs: Execution logs from Docker container runs
            additional_context: Optional additional context (e.g., detected language)
            
        Returns:
            Basic README content as a string
        """
        readme_parts = ["# Project README\n\n"]
        
        # Extract language from context if available
        language = None
        if additional_context:
            if "node" in additional_context.lower():
                language = "node"
            elif "python" in additional_context.lower():
                language = "python"
            elif "javascript" in additional_context.lower():
                language = "node"
        
        if additional_context:
            readme_parts.append("## Project Information\n\n")
            # Extract just the language part if it's in a longer string
            context_lines = additional_context.split('\n')
            for line in context_lines[:5]:  # First few lines
                if line.strip():
                    readme_parts.append(f"{line}\n")
            readme_parts.append("\n")
        
        readme_parts.append("## Project Structure\n\n")
        readme_parts.append("```\n")
        readme_parts.append(file_structure)
        readme_parts.append("\n```\n\n")
        
        # Add installation section based on detected language
        is_python = language == "python" or ("python" in file_structure.lower() and "requirements.txt" in file_structure)
        is_node = language == "node" or ("package.json" in file_structure or "node_modules" in file_structure)
        has_requirements = "requirements.txt" in file_structure
        has_package_json = "package.json" in file_structure
        
        if is_python or has_requirements:
            readme_parts.append("## Installation\n\n")
            readme_parts.append("### Prerequisites\n\n")
            readme_parts.append("- Python 3.x\n")
            readme_parts.append("- pip (Python package manager)\n\n")
            
            if has_requirements:
                readme_parts.append("### Setup\n\n")
                readme_parts.append("```bash\n")
                readme_parts.append("pip install -r requirements.txt\n")
                readme_parts.append("```\n\n")
            else:
                readme_parts.append("### Setup\n\n")
                readme_parts.append("Install dependencies as needed for this project.\n\n")
        
        elif is_node or has_package_json:
            readme_parts.append("## Installation\n\n")
            readme_parts.append("### Prerequisites\n\n")
            readme_parts.append("- Node.js (v14 or higher recommended)\n")
            readme_parts.append("- npm (Node Package Manager)\n\n")
            
            readme_parts.append("### Setup\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("npm install\n")
            readme_parts.append("```\n\n")
        
        readme_parts.append("## Usage\n\n")
        
        # Detect the main file from structure
        main_file = None
        if "server.js" in file_structure:
            main_file = "server.js"
            readme_parts.append("Start the server:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("node server.js\n")
            readme_parts.append("```\n\n")
            readme_parts.append("Or using npm:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("npm start\n")
            readme_parts.append("```\n\n")
        elif "app.js" in file_structure:
            main_file = "app.js"
            readme_parts.append("Run the application:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("node app.js\n")
            readme_parts.append("```\n\n")
        elif "index.js" in file_structure:
            main_file = "index.js"
            readme_parts.append("Run the application:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("node index.js\n")
            readme_parts.append("```\n\n")
        elif "main.py" in file_structure:
            main_file = "main.py"
            readme_parts.append("Run the application:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("python main.py\n")
            readme_parts.append("```\n\n")
        elif "app.py" in file_structure:
            main_file = "app.py"
            readme_parts.append("Run the application:\n\n")
            readme_parts.append("```bash\n")
            readme_parts.append("python app.py\n")
            readme_parts.append("```\n\n")
        else:
            if is_node:
                readme_parts.append("Run the application:\n\n")
                readme_parts.append("```bash\n")
                readme_parts.append("npm start\n")
                readme_parts.append("```\n\n")
                readme_parts.append("Or:\n\n")
                readme_parts.append("```bash\n")
                readme_parts.append("node <main_file>.js\n")
                readme_parts.append("```\n\n")
            elif is_python:
                readme_parts.append("Run the application:\n\n")
                readme_parts.append("```bash\n")
                readme_parts.append("python <main_file>.py\n")
                readme_parts.append("```\n\n")
            else:
                readme_parts.append("Run the application using the appropriate command for this project.\n\n")
        
        # Add logs section if available and informative
        if logs and len(logs.strip()) > 50:
            # Extract useful information from logs
            log_lines = logs.split('\n')
            useful_logs = []
            for line in log_lines:
                if any(keyword in line.lower() for keyword in ['error', 'warning', 'listening', 'started', 'running', 'port']):
                    useful_logs.append(line)
                    if len(useful_logs) >= 10:
                        break
            
            if useful_logs:
                readme_parts.append("## Runtime Information\n\n")
                readme_parts.append("The following information was captured during execution:\n\n")
                readme_parts.append("```\n")
                readme_parts.append("\n".join(useful_logs[:10]))
                readme_parts.append("\n```\n\n")
        
        readme_parts.append("---\n\n")
        readme_parts.append("*This README was auto-generated. ")
        readme_parts.append("For AI-enhanced README generation with detailed analysis, please install Ollama and pull a model:\n")
        readme_parts.append("```bash\n")
        readme_parts.append("ollama pull deepseek-r1:latest  # Recommended: Advanced reasoning model\n")
        readme_parts.append("# or\n")
        readme_parts.append("ollama pull llama3.2  # Fast and efficient alternative\n")
        readme_parts.append("```\n*\n")
        
        return "".join(readme_parts)
    
    def plan_user_interactions(
        self,
        file_structure: str,
        code_samples: str,
        app_type: str,
        runtime_info: Optional[Dict[str, Any]] = None,
        base_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Use AI to analyze the codebase and plan how a user would interact with the application.
        
        Args:
            file_structure: String representation of the repository file tree
            code_samples: Sample code from main files (first 5000 chars)
            app_type: Type of application ("web_server", "cli", "library", etc.)
            runtime_info: Optional runtime information from initial execution
            base_url: Optional base URL if it's a web server
            
        Returns:
            Dictionary containing interaction plan with actions to perform
        """
        if not self.has_any_models():
            # Return basic interaction plan if no AI available
            return {
                "interactions": [],
                "reasoning": "No AI model available for interaction planning",
                "app_understanding": "Unable to analyze without AI model"
            }
        
        system_prompt = (
            "You are an application tester. Analyze the codebase and create a plan for how a real user "
            "would interact with this application. Think about what features exist, what endpoints are available, "
            "what commands can be run, and what the application is designed to do. Return a JSON object with "
            "your analysis and interaction plan."
        )
        
        user_prompt_parts = [
            "Analyze this application and create a user interaction plan.\n\n",
            "## File Structure:\n",
            "```\n",
            file_structure[:2000],  # Limit size
            "\n```\n\n",
            "## Code Samples:\n",
            "```\n",
            code_samples[:3000],  # Limit size
            "\n```\n\n",
            f"## Application Type: {app_type}\n\n"
        ]
        
        if runtime_info:
            user_prompt_parts.append("## Initial Runtime Information:\n")
            if runtime_info.get('http_responses'):
                user_prompt_parts.append("Discovered endpoints:\n")
                for url in list(runtime_info['http_responses'].keys())[:10]:
                    user_prompt_parts.append(f"- {url}\n")
            user_prompt_parts.append("\n")
        
        if base_url:
            user_prompt_parts.append(f"## Base URL: {base_url}\n\n")
        
        user_prompt_parts.extend([
            "Create a JSON response with the following structure:\n",
            "{\n",
            '  "app_understanding": "Brief description of what this app does",\n',
            '  "key_features": ["feature1", "feature2", ...],\n',
            '  "interactions": [\n',
            '    {\n',
            '      "type": "http_get|http_post|http_put|http_delete|cli_command|form_submit",\n',
            '      "endpoint": "/path or command",\n',
            '      "description": "What this interaction tests",\n',
            '      "data": {} // optional data for POST/PUT requests\n',
            '    }\n',
            '  ]\n',
            "}\n\n",
            "Focus on interactions that would help understand the application's functionality. "
            "For web servers, test different endpoints, try POST requests with sample data, explore the API. "
            "For CLI tools, try different command combinations and arguments. "
            "Return ONLY valid JSON, no markdown formatting."
        ])
        
        user_prompt = "".join(user_prompt_parts)
        
        try:
            payload = {
                "model": self.model,
                "prompt": user_prompt,
                "system": system_prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,  # Lower temperature for more structured output
                    "top_p": 0.9
                }
            }
            
            # Use longer timeout for interaction planning
            timeout_duration = 90  # 90 seconds for interaction planning
            
            try:
                response = requests.post(
                    self.api_url,
                    json=payload,
                    timeout=timeout_duration
                )
                response.raise_for_status()
            except Timeout:
                # On timeout, try with a faster model if available
                try:
                    models_response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                    models_response.raise_for_status()
                    models_data = models_response.json()
                    available_models = [model.get("name", "") for model in models_data.get("models", [])]
                    
                    # Try to find a faster model
                    fast_models = ["deepseek-r1", "deepseek-v3.1", "llama3", "llama3.1", "llama3.2", "mistral", "phi3", "gemma"]
                    fallback_model = None
                    
                    for fast_model in fast_models:
                        for available in available_models:
                            if fast_model in available.lower() and available != self.model:
                                fallback_model = available.split(':')[0]
                                break
                        if fallback_model:
                            break
                    
                    if not fallback_model and available_models:
                        for available in available_models:
                            candidate = available.split(':')[0]
                            if candidate != self.model:
                                fallback_model = candidate
                                break
                    
                    if fallback_model:
                        print(f"  ⚠ Timeout with '{self.model}'. Trying faster model: {fallback_model}")
                        original_model = self.model
                        self.model = fallback_model
                        payload["model"] = self.model
                        response = requests.post(
                            self.api_url,
                            json=payload,
                            timeout=60  # Shorter timeout for retry
                        )
                        response.raise_for_status()
                except (Timeout, RequestException) as retry_e:
                    # If retry also fails, return fallback plan
                    return {
                        "interactions": [],
                        "reasoning": f"Timeout generating interaction plan: {retry_e}",
                        "app_understanding": "Unable to analyze application - request timed out"
                    }
            
            result = response.json()
            ai_response = result.get("response", "").strip()
            
            # Try to extract JSON from response (might be wrapped in markdown)
            import re
            json_match = re.search(r'\{[\s\S]*\}', ai_response)
            if json_match:
                ai_response = json_match.group(0)
            
            interaction_plan = json.loads(ai_response)
            return interaction_plan
            
        except (json.JSONDecodeError, KeyError) as e:
            # Fallback to basic plan for parsing errors
            return {
                "interactions": [],
                "reasoning": f"Failed to parse AI interaction plan: {e}",
                "app_understanding": "Unable to analyze application - invalid response format"
            }
        except RequestException as e:
            # Fallback to basic plan for request errors
            return {
                "interactions": [],
                "reasoning": f"Failed to generate AI interaction plan: {e}",
                "app_understanding": "Unable to analyze application"
            }
    
    def analyze_application_flow(
        self,
        file_structure: str,
        code_samples: str,
        runtime_info: Dict[str, Any],
        user_interaction_results: Dict[str, Any],
        interaction_plan: Dict[str, Any],
        logs: str,
        app_type: str
    ) -> Dict[str, Any]:
        """
        Comprehensive agentic analysis of the application flow, identifying what works,
        what doesn't, and suggesting improvements.
        
        This method works in an agentic manner by:
        1. Reasoning through the application architecture
        2. Analyzing runtime behavior and errors
        3. Identifying root causes of failures
        4. Suggesting actionable improvements
        
        Args:
            file_structure: Repository file structure
            code_samples: Code samples from main files
            runtime_info: Runtime execution information
            user_interaction_results: Results from user interaction testing
            interaction_plan: Planned interactions from AI
            logs: Combined execution logs
            app_type: Type of application
            
        Returns:
            Dictionary containing comprehensive analysis with:
            - overall_flow: Description of application flow
            - working_features: List of features that work
            - broken_features: List of features that don't work
            - root_causes: Analysis of why things are broken
            - suggested_improvements: Actionable suggestions
            - architecture_notes: Notes on application architecture
            - recommendations: Prioritized recommendations
        """
        if not self.has_any_models():
            return {
                "overall_flow": "Unable to analyze - no AI model available",
                "working_features": [],
                "broken_features": [],
                "root_causes": [],
                "suggested_improvements": [],
                "architecture_notes": [],
                "recommendations": []
            }
        
        system_prompt = (
            "You are an expert software architect and debugging agent. Your task is to analyze "
            "an application comprehensively and provide actionable insights. Think like an agentic AI: "
            "reason through problems, identify root causes, and suggest concrete improvements. "
            "Be thorough, specific, and prioritize your findings. Return a JSON object with your analysis."
        )
        
        # Build comprehensive prompt
        user_prompt_parts = [
            "Analyze this application comprehensively and provide detailed insights.\n\n",
            "## File Structure:\n",
            "```\n",
            file_structure[:2000],
            "\n```\n\n",
            "## Code Samples:\n",
            "```\n",
            code_samples[:4000],
            "\n```\n\n",
            f"## Application Type: {app_type}\n\n"
        ]
        
        # Add runtime information
        if runtime_info:
            user_prompt_parts.append("## Runtime Information:\n\n")
            if runtime_info.get('app_type'):
                user_prompt_parts.append(f"**Detected Type:** {runtime_info['app_type']}\n\n")
            if runtime_info.get('runtime_duration'):
                user_prompt_parts.append(f"**Runtime Duration:** {runtime_info['runtime_duration']:.1f}s\n\n")
            if runtime_info.get('exit_code') is not None:
                user_prompt_parts.append(f"**Exit Code:** {runtime_info['exit_code']}\n\n")
            
            if runtime_info.get('http_responses'):
                user_prompt_parts.append("**HTTP Endpoints Tested:**\n")
                for url, response in list(runtime_info['http_responses'].items())[:10]:
                    status = response.get('status_code', 'N/A')
                    content_type = response.get('content_type', 'N/A')
                    user_prompt_parts.append(f"- {url}: Status {status}, Content-Type: {content_type}\n")
                user_prompt_parts.append("\n")
        
        # Add interaction results
        if user_interaction_results.get('interactions_performed'):
            user_prompt_parts.append("## User Interaction Results:\n\n")
            user_prompt_parts.append(f"**Total Interactions:** {len(user_interaction_results['interactions_performed'])}\n")
            user_prompt_parts.append(f"**Successful:** {user_interaction_results.get('successful', 0)}\n")
            user_prompt_parts.append(f"**Failed:** {user_interaction_results.get('failed', 0)}\n\n")
            
            user_prompt_parts.append("**Interaction Details:**\n")
            for interaction in user_interaction_results['interactions_performed'][:15]:
                success = interaction.get('success', False)
                endpoint = interaction.get('endpoint', interaction.get('command', 'N/A'))
                description = interaction.get('description', '')
                status_code = interaction.get('status_code', '')
                error = interaction.get('error', '')
                
                status_icon = "✓" if success else "✗"
                user_prompt_parts.append(f"{status_icon} {description or endpoint}\n")
                if status_code:
                    user_prompt_parts.append(f"  Status: {status_code}\n")
                if error:
                    user_prompt_parts.append(f"  Error: {error}\n")
            user_prompt_parts.append("\n")
        
        # Add logs (key parts)
        if logs:
            user_prompt_parts.append("## Execution Logs (Key Excerpts):\n")
            user_prompt_parts.append("```\n")
            # Extract error lines and important lines
            log_lines = logs.split('\n')
            important_lines = []
            for line in log_lines:
                line_lower = line.lower()
                if any(keyword in line_lower for keyword in ['error', 'exception', 'failed', 'warning', 'listening', 'started', 'running', 'port']):
                    important_lines.append(line)
                    if len(important_lines) >= 30:
                        break
            user_prompt_parts.append('\n'.join(important_lines[:30]))
            user_prompt_parts.append("\n```\n\n")
        
        # Add interaction plan context
        if interaction_plan.get('app_understanding'):
            user_prompt_parts.append("## AI Application Understanding:\n")
            user_prompt_parts.append(f"{interaction_plan['app_understanding']}\n\n")
        
        if interaction_plan.get('key_features'):
            user_prompt_parts.append("## Key Features Identified:\n")
            for feature in interaction_plan['key_features'][:10]:
                user_prompt_parts.append(f"- {feature}\n")
            user_prompt_parts.append("\n")
        
        # Instructions for analysis
        user_prompt_parts.extend([
            "## Your Task:\n\n",
            "Provide a comprehensive JSON analysis with the following structure:\n",
            "{\n",
            '  "overall_flow": "Detailed description of how the application works, its architecture, and data flow",\n',
            '  "working_features": ["feature1", "feature2", ...],\n',
            '  "broken_features": ["feature1 with details", "feature2 with details", ...],\n',
            '  "root_causes": [\n',
            '    {\n',
            '      "issue": "Description of the issue",\n',
            '      "symptoms": ["symptom1", "symptom2"],\n',
            '      "likely_cause": "Root cause analysis",\n',
            '      "evidence": "Evidence from logs/code/runtime"\n',
            '    }\n',
            '  ],\n',
            '  "suggested_improvements": [\n',
            '    {\n',
            '      "priority": "high|medium|low",\n',
            '      "category": "bug_fix|performance|security|usability|architecture",\n',
            '      "issue": "What needs to be fixed/improved",\n',
            '      "solution": "How to fix/improve it",\n',
            '      "impact": "Expected impact of the change"\n',
            '    }\n',
            '  ],\n',
            '  "architecture_notes": ["note1", "note2", ...],\n',
            '  "recommendations": ["Prioritized recommendation 1", "Recommendation 2", ...]\n',
            "}\n\n",
            "**Important:**\n",
            "1. Be specific and actionable in your analysis\n",
            "2. Use evidence from logs, code, and runtime behavior\n",
            "3. Prioritize issues by severity and impact\n",
            "4. Provide concrete solutions, not just problems\n",
            "5. Think like an agentic AI: reason through problems step by step\n",
            "6. If you see HTTP 500 errors or connection failures, analyze why\n",
            "7. Consider missing environment variables, dependencies, or configuration\n",
            "Return ONLY valid JSON, no markdown formatting."
        ])
        
        user_prompt = "".join(user_prompt_parts)
        
        try:
            payload = {
                "model": self.model,
                "prompt": user_prompt,
                "system": system_prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,  # Lower temperature for more structured analysis
                    "top_p": 0.9
                }
            }
            
            timeout_duration = 120  # 2 minutes for comprehensive analysis
            
            try:
                response = requests.post(
                    self.api_url,
                    json=payload,
                    timeout=timeout_duration
                )
                response.raise_for_status()
            except Timeout:
                # Try with faster model
                try:
                    models_response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                    models_response.raise_for_status()
                    models_data = models_response.json()
                    available_models = [model.get("name", "") for model in models_data.get("models", [])]
                    
                    fast_models = ["deepseek-r1", "deepseek-v3.1", "llama3", "llama3.1", "llama3.2", "mistral", "phi3", "gemma"]
                    fallback_model = None
                    
                    for fast_model in fast_models:
                        for available in available_models:
                            if fast_model in available.lower() and available != self.model:
                                fallback_model = available.split(':')[0]
                                break
                        if fallback_model:
                            break
                    
                    if not fallback_model and available_models:
                        for available in available_models:
                            candidate = available.split(':')[0]
                            if candidate != self.model:
                                fallback_model = candidate
                                break
                    
                    if fallback_model:
                        print(f"  ⚠ Timeout with '{self.model}'. Trying faster model: {fallback_model}")
                        self.model = fallback_model
                        payload["model"] = self.model
                        response = requests.post(
                            self.api_url,
                            json=payload,
                            timeout=90
                        )
                        response.raise_for_status()
                except (Timeout, RequestException) as retry_e:
                    return {
                        "overall_flow": "Analysis timed out - unable to complete comprehensive analysis",
                        "working_features": [],
                        "broken_features": ["Analysis request timed out"],
                        "root_causes": [{"issue": "Timeout", "likely_cause": "Model too slow or request too large"}],
                        "suggested_improvements": [],
                        "architecture_notes": [],
                        "recommendations": ["Try using a faster model or reducing codebase size"]
                    }
            
            result = response.json()
            ai_response = result.get("response", "").strip()
            
            # Extract JSON from response
            import re
            json_match = re.search(r'\{[\s\S]*\}', ai_response)
            if json_match:
                ai_response = json_match.group(0)
            
            analysis = json.loads(ai_response)
            return analysis
            
        except (json.JSONDecodeError, KeyError) as e:
            # Fallback analysis based on available data
            return self._generate_fallback_analysis(runtime_info, user_interaction_results, logs)
        except RequestException as e:
            return {
                "overall_flow": "Unable to analyze - request failed",
                "working_features": [],
                "broken_features": [f"Analysis request failed: {str(e)[:100]}"],
                "root_causes": [],
                "suggested_improvements": [],
                "architecture_notes": [],
                "recommendations": []
            }
    
    def _generate_fallback_analysis(
        self,
        runtime_info: Dict[str, Any],
        user_interaction_results: Dict[str, Any],
        logs: str
    ) -> Dict[str, Any]:
        """Generate a basic analysis when AI parsing fails."""
        working = []
        broken = []
        root_causes = []
        improvements = []
        
        # Analyze HTTP responses
        if runtime_info.get('http_responses'):
            for url, response in runtime_info['http_responses'].items():
                status = response.get('status_code', 0)
                if 200 <= status < 400:
                    working.append(f"Endpoint {url} responds successfully (Status {status})")
                else:
                    broken.append(f"Endpoint {url} returns error status {status}")
                    if status == 500:
                        root_causes.append({
                            "issue": f"HTTP 500 error on {url}",
                            "symptoms": ["Server returns 500 Internal Server Error"],
                            "likely_cause": "Application error, missing dependencies, or configuration issue",
                            "evidence": f"Status code {status} from {url}"
                        })
                        improvements.append({
                            "priority": "high",
                            "category": "bug_fix",
                            "issue": f"Fix HTTP 500 error on {url}",
                            "solution": "Check application logs, verify dependencies are installed, check environment variables",
                            "impact": "Critical - endpoint is non-functional"
                        })
        
        # Analyze interaction results
        if user_interaction_results.get('interactions_performed'):
            successful = user_interaction_results.get('successful', 0)
            failed = user_interaction_results.get('failed', 0)
            
            if successful > 0:
                working.append(f"{successful} user interactions succeeded")
            if failed > 0:
                broken.append(f"{failed} user interactions failed")
                
                for interaction in user_interaction_results['interactions_performed']:
                    if not interaction.get('success'):
                        error = interaction.get('error', '')
                        if 'Connection' in error or 'RemoteDisconnected' in error:
                            root_causes.append({
                                "issue": "Connection failures during interactions",
                                "symptoms": ["Connection aborted", "Remote end closed connection"],
                                "likely_cause": "Application crashed or stopped responding",
                                "evidence": error
                            })
        
        return {
            "overall_flow": "Basic analysis - unable to generate comprehensive AI analysis",
            "working_features": working,
            "broken_features": broken,
            "root_causes": root_causes,
            "suggested_improvements": improvements,
            "architecture_notes": ["Analysis limited due to parsing error"],
            "recommendations": ["Review logs for detailed error information", "Check application configuration"]
        }
    
    def execute_interaction_plan(
        self,
        interaction_plan: Dict[str, Any],
        base_url: Optional[str] = None,
        ports: Optional[Dict[str, int]] = None,
        container: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Execute the AI-planned interactions and return results.
        
        Args:
            interaction_plan: Plan generated by plan_user_interactions
            base_url: Base URL for web applications
            ports: Port mappings if available
            container: Optional Docker container (will be stopped after interactions)
            
        Returns:
            Dictionary with interaction results
        """
        results = {
            "interactions_performed": [],
            "successful": 0,
            "failed": 0,
            "discoveries": []
        }
        
        if not interaction_plan.get("interactions"):
            return results
        
        # Determine base URL
        if not base_url and ports:
            # Use first available port
            for container_port, host_port in ports.items():
                base_url = f"http://localhost:{host_port}"
                break
        
        for interaction in interaction_plan.get("interactions", [])[:20]:  # Limit to 20 interactions
            interaction_type = interaction.get("type", "")
            endpoint = interaction.get("endpoint", "")
            description = interaction.get("description", "")
            data = interaction.get("data", {})
            
            try:
                if interaction_type.startswith("http_"):
                    method = interaction_type.replace("http_", "").upper()
                    url = f"{base_url}{endpoint}" if base_url and endpoint.startswith("/") else endpoint
                    
                    if method == "GET":
                        response = requests.get(url, timeout=5, allow_redirects=True)
                    elif method == "POST":
                        response = requests.post(url, json=data, timeout=5, allow_redirects=True)
                    elif method == "PUT":
                        response = requests.put(url, json=data, timeout=5, allow_redirects=True)
                    elif method == "DELETE":
                        response = requests.delete(url, timeout=5, allow_redirects=True)
                    else:
                        continue
                    
                    result_entry = {
                        "type": interaction_type,
                        "endpoint": url,
                        "description": description,
                        "status_code": response.status_code,
                        "success": 200 <= response.status_code < 400,
                        "response_preview": response.text[:500],
                        "content_type": response.headers.get("Content-Type", ""),
                        "response_size": len(response.content)
                    }
                    
                    if result_entry["success"]:
                        results["successful"] += 1
                    else:
                        results["failed"] += 1
                    
                    results["interactions_performed"].append(result_entry)
                    
                    # Extract discoveries
                    if result_entry["success"] and description:
                        results["discoveries"].append(f"{description}: {url} returned {response.status_code}")
                
                elif interaction_type == "cli_command":
                    # CLI commands would need to be executed in container
                    # For now, just record the plan
                    results["interactions_performed"].append({
                        "type": "cli_command",
                        "command": endpoint,
                        "description": description,
                        "note": "CLI interaction planned but not executed in this context"
                    })
            
            except Exception as e:
                results["failed"] += 1
                results["interactions_performed"].append({
                    "type": interaction_type,
                    "endpoint": endpoint,
                    "description": description,
                    "error": str(e)[:200],
                    "success": False  # Explicitly mark as failed
                })
        
        # Stop container if provided
        if container:
            try:
                container.stop(timeout=5)
                container.remove(force=True)
            except Exception:
                pass
        
        return results


if __name__ == "__main__":
    # Example usage
    try:
        agent = AIAgent(model="deepseek-r1:latest")
        
        # Check if model is available
        if not agent.check_model_available():
            print(f"Warning: Model '{agent.model}' might not be available.")
            print("Available models can be checked with: ollama list")
        
        # Example file structure and logs
        example_structure = """project/
├── main.py
├── requirements.txt
└── README.md"""
        
        example_logs = """Successfully installed package1==1.0.0 package2==2.0.0
Running main.py...
Application started on port 8000"""
        
        print("Generating README...")
        readme = agent.generate_readme(
            file_structure=example_structure,
            logs=example_logs,
            additional_context="Python project"
        )
        
        print("\n" + "="*50)
        print("Generated README:")
        print("="*50)
        print(readme)
        
    except Exception as e:
        print(f"Error: {e}")

