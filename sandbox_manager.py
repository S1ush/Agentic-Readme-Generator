"""
Phase 2: Sandbox (Docker) Module
SandboxManager class for Docker container management and execution.
"""

from pathlib import Path
from typing import Optional, Literal
import docker
from docker.errors import DockerException, BuildError, ContainerError, APIError


class SandboxManager:
    """
    Manages Docker containers for isolated code execution.
    
    Handles:
    - Dynamic Dockerfile generation based on language
    - Docker image building
    - Container execution with log capture
    - Automatic container cleanup
    """
    
    def __init__(self):
        """
        Initialize SandboxManager with Docker client.
        
        Raises:
            DockerException: If Docker daemon is not accessible
        """
        try:
            self.client = docker.from_env()
            # Test connection
            self.client.ping()
        except DockerException as e:
            raise RuntimeError(f"Failed to connect to Docker daemon: {e}") from e
    
    def generate_dockerfile(
        self, 
        language: Literal["python", "node", "unknown"], 
        repo_path: Path
    ) -> Path:
        """
        Generate a Dockerfile in the repository path based on the detected language.
        
        Args:
            language: Project language ("python", "node", or "unknown")
            repo_path: Path to the repository directory
            
        Returns:
            Path to the generated Dockerfile
            
        Raises:
            ValueError: If language cannot be determined and no fallback is available
            IOError: If Dockerfile cannot be written
        """
        repo_path = Path(repo_path)
        if not repo_path.exists():
            raise ValueError(f"Repository path does not exist: {repo_path}")
        
        # If language is unknown, try to detect it by looking for files
        if language == "unknown":
            has_python = False
            has_node = False
            
            try:
                # Check for Python files (skip .git directory)
                for py_file in repo_path.rglob("*.py"):
                    if ".git" not in str(py_file):
                        has_python = True
                        break
                
                # Check for Node.js files (skip .git directory)
                for ext in ["*.js", "*.ts", "*.jsx", "*.tsx", "*.mjs"]:
                    for js_file in repo_path.rglob(ext):
                        if ".git" not in str(js_file):
                            has_node = True
                            break
                    if has_node:
                        break
            except (PermissionError, OSError):
                pass
            
            if has_python and not has_node:
                language = "python"
            elif has_node and not has_python:
                language = "node"
            elif has_python:
                # If both exist, prefer Python
                language = "python"
            else:
                # No detectable files, default to Python as it's common
                language = "python"
                print("⚠ Warning: Could not detect language, defaulting to Python")
        
        if language not in ["python", "node"]:
            raise ValueError(f"Unsupported language: {language}. Must be 'python' or 'node'")
        
        dockerfile_path = repo_path / "Dockerfile"
        
        if language == "python":
            # Check if requirements.txt exists
            has_requirements = (repo_path / "requirements.txt").exists()
            
            # Try to find the main Python entry point
            main_file = None
            for possible_main in ["main.py", "app.py", "run.py", "__main__.py"]:
                if (repo_path / possible_main).exists():
                    main_file = possible_main
                    break
            
            # If no common entry point found, look for .py files in root
            if main_file is None:
                try:
                    py_files = [f for f in repo_path.iterdir() 
                               if f.is_file() and f.suffix == ".py" and f.name != "__init__.py"]
                    if py_files:
                        # Use the first Python file found (sorted for consistency)
                        main_file = sorted(py_files)[0].name
                except (PermissionError, OSError):
                    pass
            
            # Default to main.py if nothing found
            if main_file is None:
                main_file = "main.py"
            
            if has_requirements:
                dockerfile_content = f"""FROM python:3.9-slim

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application
COPY . .

CMD ["python", "{main_file}"]
"""
            else:
                # No requirements.txt, just copy everything
                dockerfile_content = f"""FROM python:3.9-slim

WORKDIR /app

# Copy the application
COPY . .

CMD ["python", "{main_file}"]
"""
        else:  # language == "node"
            # Check if package.json exists
            has_package_json = (repo_path / "package.json").exists()
            
            if has_package_json:
                dockerfile_content = """FROM node:18-alpine

WORKDIR /app

# Copy package files first for better caching
COPY package*.json ./
RUN npm install

# Copy the rest of the application
COPY . .

CMD ["npm", "start"]
"""
            else:
                # No package.json, just copy everything
                dockerfile_content = """FROM node:18-alpine

WORKDIR /app

# Copy the application
COPY . .

CMD ["node", "index.js"]
"""
        
        try:
            with open(dockerfile_path, 'w', encoding='utf-8') as f:
                f.write(dockerfile_content)
            return dockerfile_path
        except IOError as e:
            raise IOError(f"Failed to write Dockerfile: {e}")
    
    def build_image(self, repo_path: Path, tag_name: str) -> docker.models.images.Image:
        """
        Build a Docker image from the repository path.
        
        Args:
            repo_path: Path to the repository directory (must contain Dockerfile)
            tag_name: Tag name for the Docker image (e.g., "auto-readme:test")
            
        Returns:
            Docker Image object
            
        Raises:
            BuildError: If image build fails
            DockerException: If Docker operation fails
        """
        repo_path = Path(repo_path)
        dockerfile_path = repo_path / "Dockerfile"
        
        if not dockerfile_path.exists():
            raise FileNotFoundError(f"Dockerfile not found at {dockerfile_path}")
        
        try:
            # Build the image
            image, build_logs = self.client.images.build(
                path=str(repo_path),
                tag=tag_name,
                rm=True,  # Remove intermediate containers
                forcerm=True  # Force remove intermediate containers
            )
            
            # Log build output (optional, for debugging)
            for log in build_logs:
                if 'stream' in log:
                    print(log['stream'].strip())
            
            return image
            
        except BuildError as e:
            # BuildError requires build_log when creating new instances
            # So we'll wrap the original exception in RuntimeError with context
            error_msg = f"Failed to build Docker image '{tag_name}'"
            if hasattr(e, 'build_log') and e.build_log:
                # Try to extract useful error information from build log
                try:
                    error_details = []
                    for log_entry in e.build_log:
                        if isinstance(log_entry, dict):
                            if 'error' in log_entry:
                                error_details.append(str(log_entry['error']))
                            elif 'stream' in log_entry:
                                stream = str(log_entry['stream'])
                                if 'error' in stream.lower() or 'failed' in stream.lower():
                                    error_details.append(stream.strip())
                    if error_details:
                        error_msg += f"\nBuild errors:\n" + "\n".join(error_details[-5:])  # Last 5 error lines
                except Exception:
                    error_msg += f": {str(e)}"
            else:
                error_msg += f": {str(e)}"
            raise RuntimeError(error_msg) from e
        except DockerException as e:
            raise RuntimeError(f"Docker error during build: {e}") from e
    
    def run_command(
        self, 
        image: docker.models.images.Image, 
        command: str,
        working_dir: str = "/app"
    ) -> tuple[str, int]:
        """
        Run a command inside a Docker container and capture output.
        
        Args:
            image: Docker Image object to run
            command: Command to execute (e.g., "pip install -r requirements.txt")
            working_dir: Working directory inside container (default: "/app")
            
        Returns:
            Tuple of (output_logs, exit_code)
            
        Raises:
            ContainerError: If container execution fails
            DockerException: If Docker operation fails
        """
        container: Optional[docker.models.containers.Container] = None
        
        try:
            # Create and start container
            container = self.client.containers.run(
                image.id,
                command=command,
                detach=True,
                working_dir=working_dir,
                remove=False,  # We'll remove manually after capturing logs
                stdout=True,
                stderr=True
            )
            
            # Wait for container to finish
            exit_code = container.wait()['StatusCode']
            
            # Capture logs
            logs = container.logs(stdout=True, stderr=True).decode('utf-8', errors='replace')
            
            return logs, exit_code
            
        except ContainerError as e:
            # Container ran but exited with non-zero code
            if container:
                logs = container.logs(stdout=True, stderr=True).decode('utf-8', errors='replace')
                exit_code = container.attrs['State']['ExitCode']
                # Clean up before raising
                try:
                    container.remove(force=True)
                except:
                    pass
                return logs, exit_code
            raise RuntimeError(f"Container execution error: {e}") from e
        except DockerException as e:
            raise RuntimeError(f"Docker error during execution: {e}") from e
        finally:
            # Always cleanup container
            if container:
                try:
                    container.remove(force=True)
                except APIError:
                    # Container might already be removed
                    pass
    
    def remove_image(self, image_tag: str) -> None:
        """
        Remove a Docker image by tag.
        
        Args:
            image_tag: Tag of the image to remove
            
        Raises:
            APIError: If image removal fails
        """
        try:
            self.client.images.remove(image_tag, force=True)
        except APIError as e:
            # Image might not exist, which is fine
            if e.status_code != 404:
                raise RuntimeError(f"Failed to remove image '{image_tag}': {e}") from e


if __name__ == "__main__":
    # Example usage
    from repo_manager import RepoManager
    
    try:
        # Initialize managers
        sandbox = SandboxManager()
        repo_manager = RepoManager()
        
        # Clone a test repository
        test_url = "https://github.com/octocat/Hello-World.git"
        repo_path = repo_manager.clone_repo(test_url)
        language = repo_manager.detect_language()
        
        print(f"Detected language: {language}")
        
        # Generate Dockerfile
        dockerfile_path = sandbox.generate_dockerfile(language, repo_path)
        print(f"Dockerfile generated at: {dockerfile_path}")
        
        # Build image
        tag_name = "auto-readme:test"
        image = sandbox.build_image(repo_path, tag_name)
        print(f"Image built: {image.tags}")
        
        # Run a test command
        if language == "python":
            logs, exit_code = sandbox.run_command(image, "python --version")
        else:
            logs, exit_code = sandbox.run_command(image, "node --version")
        
        print(f"\nCommand output:\n{logs}")
        print(f"Exit code: {exit_code}")
        
        # Cleanup
        sandbox.remove_image(tag_name)
        repo_manager.cleanup()
        
    except Exception as e:
        print(f"Error: {e}")

