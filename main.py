"""
Auto-Readme Agent - Main Orchestration Script
Orchestrates the complete flow: clone → analyze → build → execute → generate README
"""

import sys
from pathlib import Path
from typing import Optional

from repo_manager import RepoManager
from sandbox_manager import SandboxManager
from ai_agent import AIAgent


class AutoReadmeAgent:
    """
    Main orchestrator for the Auto-Readme generation pipeline.
    """
    
    def __init__(self):
        """Initialize all managers."""
        self.repo_manager: Optional[RepoManager] = None
        self.sandbox_manager: Optional[SandboxManager] = None
        self.ai_agent: Optional[AIAgent] = None
        self.repo_path: Optional[Path] = None
        self.language: Optional[str] = None
        self.image_tag: str = "auto-readme:latest"
    
    def run(self, github_url: str) -> Path:
        """
        Execute the complete Auto-Readme generation pipeline.
        
        Args:
            github_url: GitHub repository URL to process
            
        Returns:
            Path to the generated README file
            
        Raises:
            Exception: If any step in the pipeline fails
        """
        try:
            print("=" * 60)
            print("Auto-Readme Agent - Starting Pipeline")
            print("=" * 60)
            
            # Step 1: Clone and analyze repository
            print("\n[1/5] Cloning repository and analyzing structure...")
            self.repo_manager = RepoManager()
            self.repo_path = self.repo_manager.clone_repo(github_url)
            print(f"✓ Repository cloned to: {self.repo_path}")
            
            # Detect language
            self.language = self.repo_manager.detect_language()
            print(f"✓ Detected language: {self.language}")
            
            # Get file structure
            file_tree = self.repo_manager.scout()
            print(f"✓ File structure analyzed ({len(file_tree.splitlines())} lines)")
            
            # Step 2: Generate Dockerfile and build image
            print("\n[2/5] Generating Dockerfile and building Docker image...")
            self.sandbox_manager = SandboxManager()
            
            dockerfile_path = self.sandbox_manager.generate_dockerfile(
                self.language, 
                self.repo_path
            )
            print(f"✓ Dockerfile generated at: {dockerfile_path}")
            
            image = self.sandbox_manager.build_image(self.repo_path, self.image_tag)
            print(f"✓ Docker image built: {self.image_tag}")
            
            # Step 3: Run installation command
            print("\n[3/5] Running installation command in container...")
            install_command = self._get_install_command(self.language)
            print(f"  Running: {install_command}")
            
            install_logs, exit_code = self.sandbox_manager.run_command(
                image, 
                install_command
            )
            
            if exit_code == 0:
                print("✓ Installation completed successfully")
            else:
                print(f"⚠ Installation exited with code {exit_code} (continuing anyway)")
            
            print(f"✓ Captured {len(install_logs)} characters of logs")
            
            # Step 4: Initialize AI Agent and generate README
            print("\n[4/5] Generating README with AI...")
            self.ai_agent = AIAgent()
            
            # Check if any models are available
            if not self.ai_agent.has_any_models():
                print("⚠ Warning: No Ollama models found. Generating basic README template instead.")
                print("  To enable AI-powered README generation, install a model:")
                print(f"    ollama pull {self.ai_agent.model}")
                print("  Or any other model: ollama pull llama3.1, ollama pull mistral, etc.")
                readme_content = self.ai_agent.generate_basic_readme(
                    file_structure=file_tree,
                    logs=install_logs,
                    additional_context=f"Detected language: {self.language}"
                )
                print("✓ Basic README template generated")
            elif not self.ai_agent.check_model_available():
                print(f"⚠ Warning: Model '{self.ai_agent.model}' not found, but other models are available.")
                print("  Attempting to use an available model...")
                print("  Sending request to Ollama (this may take a moment)...")
                try:
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    print("✓ README generated successfully")
                except Exception as e:
                    print(f"⚠ Failed to generate AI README: {e}")
                    print("  Falling back to basic README template...")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    print("✓ Basic README template generated")
            else:
                print("  Sending request to Ollama (this may take a moment)...")
                try:
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    # Validate the generated content
                    if len(readme_content.strip()) < 200:
                        print(f"⚠ Warning: Generated README seems too short ({len(readme_content)} chars).")
                        print("  Falling back to basic README template...")
                        readme_content = self.ai_agent.generate_basic_readme(
                            file_structure=file_tree,
                            logs=install_logs,
                            additional_context=f"Detected language: {self.language}"
                        )
                        print("✓ Basic README template generated")
                    else:
                        print("✓ README generated successfully")
                except Exception as e:
                    print(f"⚠ Failed to generate AI README: {e}")
                    print("  Falling back to basic README template...")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=install_logs,
                        additional_context=f"Detected language: {self.language}"
                    )
                    print("✓ Basic README template generated")
            
            # Step 5: Save README
            print("\n[5/5] Saving generated README...")
            output_path = Path("GENERATED_README.md")
            
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(readme_content)
            
            print(f"✓ README saved to: {output_path.absolute()}")
            
            print("\n" + "=" * 60)
            print("Pipeline completed successfully!")
            print("=" * 60)
            
            return output_path
            
        except Exception as e:
            print(f"\n❌ Error during pipeline execution: {e}")
            raise
        finally:
            # Cleanup
            self._cleanup()
    
    def _get_install_command(self, language: str) -> str:
        """
        Get the appropriate installation command based on language.
        
        Args:
            language: Detected language ("python", "node", or "unknown")
            
        Returns:
            Installation command string
        """
        if language == "python":
            return "pip install -r requirements.txt || echo 'No requirements.txt found'"
        elif language == "node":
            return "npm install"
        else:
            # For unknown languages, try Python first (most common), then Node
            return "if [ -f requirements.txt ]; then pip install -r requirements.txt; elif [ -f package.json ]; then npm install; else echo 'No dependency file found'; fi"
    
    def _cleanup(self) -> None:
        """Clean up resources (containers, images, temp directories)."""
        print("\n[Cleanup] Removing temporary resources...")
        
        try:
            if self.sandbox_manager:
                self.sandbox_manager.remove_image(self.image_tag)
                print("✓ Docker image removed")
        except Exception as e:
            print(f"⚠ Warning: Failed to remove Docker image: {e}")
        
        try:
            if self.repo_manager:
                self.repo_manager.cleanup()
                print("✓ Temporary repository directory removed")
        except Exception as e:
            print(f"⚠ Warning: Failed to cleanup repository: {e}")


def main():
    """Main entry point for the Auto-Readme Agent."""
    print("\n" + "=" * 60)
    print("Auto-Readme Agent")
    print("=" * 60)
    print("\nThis tool will:")
    print("  1. Clone a GitHub repository")
    print("  2. Analyze its structure")
    print("  3. Build and run it in Docker")
    print("  4. Generate a README using AI")
    print("\n" + "-" * 60)
    
    # Get GitHub URL from user
    github_url = input("\nEnter GitHub repository URL: ").strip()
    
    if not github_url:
        print("❌ Error: GitHub URL cannot be empty")
        sys.exit(1)
    
    # Validate URL format (basic check)
    if not (github_url.startswith("http://") or github_url.startswith("https://")):
        if "github.com" in github_url:
            # User might have entered just the path, add https://
            github_url = f"https://{github_url}" if not github_url.startswith("http") else github_url
        else:
            print("❌ Error: Please provide a valid GitHub URL")
            sys.exit(1)
    
    # Initialize and run the agent
    agent = AutoReadmeAgent()
    
    try:
        output_path = agent.run(github_url)
        print(f"\n✅ Success! README generated at: {output_path.absolute()}\n")
    except KeyboardInterrupt:
        print("\n\n⚠ Operation cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

