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
        
        # Test connection
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
        except ConnectionError:
            raise ConnectionError(
                f"Failed to connect to Ollama at {self.base_url}. "
                "Please ensure Ollama is running."
            )
        except RequestException as e:
            raise ConnectionError(f"Error connecting to Ollama: {e}")
    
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
            "Generate a complete README.md file:"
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
        
        try:
            response = requests.post(
                self.api_url,
                json=payload,
                timeout=120  # README generation might take time
            )
            response.raise_for_status()
            
            # Parse response
            result = response.json()
            
            if "response" not in result:
                raise ValueError("Invalid response format from Ollama API")
            
            readme_content = result["response"].strip()
            
            # Ensure it starts with proper markdown if not already
            if not readme_content.startswith("#"):
                # Try to extract just the README content if model wrapped it
                if "```markdown" in readme_content:
                    # Extract content between markdown code blocks
                    start = readme_content.find("```markdown") + len("```markdown")
                    end = readme_content.find("```", start)
                    if end != -1:
                        readme_content = readme_content[start:end].strip()
                elif "```" in readme_content:
                    # Extract content between code blocks
                    start = readme_content.find("```") + 3
                    end = readme_content.find("```", start)
                    if end != -1:
                        readme_content = readme_content[start:end].strip()
            
            return readme_content
            
        except Timeout:
            raise RequestException(
                f"Request to Ollama timed out. The model '{self.model}' might be too slow "
                "or the request is too large."
            )
        except RequestException as e:
            raise RequestException(f"Failed to generate README: {e}")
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

