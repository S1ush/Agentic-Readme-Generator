"""
Phase 3: The Intelligence (Ollama) Module
AIAgent class for interacting with local Ollama LLM to generate README files.
"""

import json
from typing import Optional
import requests
from requests.exceptions import RequestException, ConnectionError, Timeout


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
        model: str = "llama3"
    ):
        """
        Initialize AIAgent with Ollama connection settings.
        
        Args:
            base_url: Base URL for Ollama API (default: "http://localhost:11434")
            model: Model name to use (default: "llama3")
            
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
        additional_context: Optional[str] = None
    ) -> str:
        """
        Generate a README.md file based on file structure and execution logs.
        
        Args:
            file_structure: String representation of the repository file tree
            logs: Execution logs from Docker container runs
            additional_context: Optional additional context (e.g., detected language)
            
        Returns:
            Generated README content as a string
            
        Raises:
            RequestException: If API request fails
            ValueError: If response is invalid
        """
        system_prompt = (
            "You are a technical writer. Write a README based on this code structure "
            "and these runtime logs. Create a comprehensive, well-formatted README.md "
            "that includes: project description, installation instructions, usage examples, "
            "and any relevant information from the execution logs. Use proper markdown formatting."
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
            "\n```\n\n",
            "Please generate a complete, comprehensive README.md file for this project. ",
            "Include sections for: project description, installation instructions, usage examples, ",
            "and any other relevant information. Do NOT just repeat the installation commands from the logs. ",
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
        
        try:
            response = requests.post(
                self.api_url,
                json=payload,
                timeout=120  # README generation might take time
            )
            response.raise_for_status()
        except Timeout:
            raise RequestException(
                f"Request to Ollama timed out. The model '{self.model}' might be too slow "
                "or the request is too large."
            )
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
                                    timeout=120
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
        readme_parts = ["# Project README\n"]
        
        if additional_context:
            readme_parts.append(f"## Project Information\n\n")
            readme_parts.append(f"**Language:** {additional_context}\n\n")
        
        readme_parts.append("## Project Structure\n\n")
        readme_parts.append("```\n")
        readme_parts.append(file_structure)
        readme_parts.append("\n```\n\n")
        
        # Add installation section if relevant
        is_python = additional_context and "python" in additional_context.lower()
        has_requirements = "requirements.txt" in file_structure
        
        if is_python or has_requirements:
            readme_parts.append("## Installation\n\n")
            readme_parts.append("### Prerequisites\n\n")
            readme_parts.append("- Python 3.x\n")
            readme_parts.append("- Docker (for containerized execution)\n\n")
            
            if has_requirements:
                readme_parts.append("### Setup\n\n")
                readme_parts.append("```bash\n")
                readme_parts.append("pip install -r requirements.txt\n")
                readme_parts.append("```\n\n")
            elif is_python:
                readme_parts.append("### Setup\n\n")
                readme_parts.append("No requirements.txt found. Install dependencies manually if needed.\n\n")
        
        readme_parts.append("## Usage\n\n")
        readme_parts.append("Run the application:\n\n")
        readme_parts.append("```bash\n")
        # Try to detect the main file from structure
        if "todo.py" in file_structure:
            readme_parts.append("python todo.py\n")
        elif "main.py" in file_structure:
            readme_parts.append("python main.py\n")
        elif "app.py" in file_structure:
            readme_parts.append("python app.py\n")
        else:
            readme_parts.append("python <main_file>.py\n")
        readme_parts.append("```\n\n")
        
        readme_parts.append("---\n\n")
        readme_parts.append("*This README was auto-generated. ")
        readme_parts.append("For AI-enhanced README generation, please install Ollama and pull a model: `ollama pull llama3`*\n")
        
        return "".join(readme_parts)


if __name__ == "__main__":
    # Example usage
    try:
        agent = AIAgent(model="llama3")
        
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

