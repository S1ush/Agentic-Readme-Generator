"""
Phase 2: Sandbox (Docker) Module
SandboxManager class for Docker container management and execution.
"""

from pathlib import Path
from typing import Optional, Literal, Dict, Tuple, Any
import docker
from docker.errors import DockerException, BuildError, ContainerError, APIError
import time
import requests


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
    
    def run_application(
        self,
        image: docker.models.images.Image,
        command: Optional[str] = None,
        ports: Optional[Dict[str, int]] = None,
        timeout: int = 30,
        working_dir: str = "/app"
    ) -> Tuple[str, int, Dict[str, Any]]:
        """
        Run the application in a container and capture runtime behavior.
        
        Args:
            image: Docker Image object to run
            command: Command to execute (None uses CMD from Dockerfile)
            ports: Port mappings (e.g., {"5000/tcp": 5000} for Flask)
            timeout: Maximum time to wait for application (seconds)
            working_dir: Working directory inside container
            
        Returns:
            Tuple of (logs, exit_code, runtime_info)
            runtime_info contains: ports_checked, http_responses, startup_time, etc.
        """
        container: Optional[docker.models.containers.Container] = None
        runtime_info = {
            "ports_checked": [],
            "http_responses": {},
            "startup_time": None,
            "app_type": "unknown",
            "interactions": []
        }
        
        try:
            # Start container with port mappings if provided
            container_kwargs = {
                "image": image.id,
                "detach": True,
                "working_dir": working_dir,
                "stdout": True,
                "stderr": True,
                "remove": False
            }
            
            if ports:
                container_kwargs["ports"] = ports
            
            if command:
                container_kwargs["command"] = command
            
            container = self.client.containers.run(**container_kwargs)
            
            start_time = time.time()
            runtime_info["startup_time"] = start_time
            
            # Wait a bit for app to start
            time.sleep(2)
            
            # Check if container is still running (indicates long-running app like web server)
            container.reload()
            is_running = container.status == "running"
            
            # If running, try to interact with it
            if is_running and ports:
                runtime_info["app_type"] = "web_server"
                # Try to make HTTP requests to common ports
                for container_port, host_port in ports.items():
                    port_num = container_port.split('/')[0]
                    runtime_info["ports_checked"].append(int(port_num))
                    
                    # Try HTTP requests to root and common endpoints
                    endpoints_to_try = ["/", "/health", "/api", "/status", "/index", "/home"]
                    
                    for protocol in ["http"]:  # Start with http only
                        for host in ["localhost", "127.0.0.1"]:
                            base_url = f"{protocol}://{host}:{host_port}"
                            
                            # Try root endpoint
                            try:
                                response = requests.get(base_url, timeout=3, allow_redirects=True)
                                runtime_info["http_responses"][base_url] = {
                                    "status_code": response.status_code,
                                    "headers": dict(response.headers),
                                    "content_length": len(response.content),
                                    "content_preview": response.text[:1000],
                                    "content_type": response.headers.get("Content-Type", "unknown")
                                }
                                runtime_info["interactions"].append(
                                    f"HTTP GET {base_url} -> {response.status_code} ({len(response.content)} bytes)"
                                )
                                
                                # If successful, try other endpoints
                                if response.status_code == 200:
                                    for endpoint in endpoints_to_try[1:]:  # Skip root
                                        try:
                                            url = f"{base_url}{endpoint}"
                                            ep_response = requests.get(url, timeout=2, allow_redirects=True)
                                            if ep_response.status_code != 404:
                                                runtime_info["http_responses"][url] = {
                                                    "status_code": ep_response.status_code,
                                                    "content_preview": ep_response.text[:500]
                                                }
                                                runtime_info["interactions"].append(
                                                    f"HTTP GET {url} -> {ep_response.status_code}"
                                                )
                                        except:
                                            pass
                            except (requests.exceptions.RequestException, Exception) as e:
                                runtime_info["interactions"].append(
                                    f"HTTP GET {base_url} -> Failed: {str(e)[:100]}"
                                )
            elif is_running:
                # Long-running but no ports - might be a CLI or background service
                runtime_info["app_type"] = "long_running"
                # Try to get more info from logs
                try:
                    partial_logs = container.logs(stdout=True, stderr=True, tail=50).decode('utf-8', errors='replace')
                    runtime_info["startup_logs"] = partial_logs
                except:
                    pass
            
            # Wait for container to finish or timeout
            elapsed = 0
            while elapsed < timeout and is_running:
                time.sleep(1)
                elapsed += 1
                container.reload()
                is_running = container.status == "running"
            
            # If still running, stop it
            if is_running:
                container.stop(timeout=5)
                runtime_info["stopped_manually"] = True
            
            # Get exit code
            container.reload()
            exit_code = container.attrs.get('State', {}).get('ExitCode', 0)
            
            # Capture all logs
            logs = container.logs(stdout=True, stderr=True).decode('utf-8', errors='replace')
            
            runtime_info["runtime_duration"] = time.time() - start_time
            runtime_info["exit_code"] = exit_code
            
            return logs, exit_code, runtime_info
            
        except Exception as e:
            if container:
                try:
                    container.stop(timeout=5)
                    logs = container.logs(stdout=True, stderr=True).decode('utf-8', errors='replace')
                    container.reload()
                    exit_code = container.attrs.get('State', {}).get('ExitCode', 1)
                    return logs, exit_code, runtime_info
                except:
                    pass
            raise RuntimeError(f"Error running application: {e}") from e
        finally:
            if container:
                try:
                    container.remove(force=True)
                except APIError:
                    pass
    
    def detect_application_type(self, repo_path: Path) -> str:
        """
        Detect the type of application (web server, CLI, library, etc.).
        
        Args:
            repo_path: Path to the repository
            
        Returns:
            Application type: "web_server", "cli", "library", "unknown"
        """
        repo_path = Path(repo_path)
        
        # Check for web server indicators
        web_indicators = [
            "app.py", "server.py", "main.py", "index.js", "server.js",
            "flask", "django", "express", "fastapi", "uvicorn", "gunicorn"
        ]
        
        # Check file contents for web server keywords
        for file_path in repo_path.rglob("*.py"):
            if ".git" not in str(file_path):
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore').lower()
                    if any(indicator in content for indicator in ["flask", "django", "fastapi", "app.run", "uvicorn", "gunicorn"]):
                        return "web_server"
                except:
                    pass
        
        for file_path in repo_path.rglob("*.js"):
            if ".git" not in str(file_path):
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore').lower()
                    if any(indicator in content for indicator in ["express", "app.listen", "http.createServer", "koa", "hapi"]):
                        return "web_server"
                except:
                    pass
        
        # Check package.json for start scripts
        package_json = repo_path / "package.json"
        if package_json.exists():
            try:
                import json
                pkg = json.loads(package_json.read_text())
                scripts = pkg.get("scripts", {})
                if any("start" in k.lower() or "server" in k.lower() for k in scripts.keys()):
                    return "web_server"
            except:
                pass
        
        # Check for CLI indicators
        cli_indicators = ["argparse", "click", "sys.argv", "commander", "yargs"]
        for file_path in repo_path.rglob("*.py"):
            if ".git" not in str(file_path):
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore').lower()
                    if any(indicator in content for indicator in cli_indicators):
                        return "cli"
                except:
                    pass
        
        # Default to unknown
        return "unknown"
    
    def run_application_background(
        self,
        image: docker.models.images.Image,
        ports: Optional[Dict[str, int]] = None,
        working_dir: str = "/app"
    ) -> docker.models.containers.Container:
        """
        Run the application in the background and return the container.
        Useful for keeping the app running while performing interactions.
        
        Args:
            image: Docker Image object to run
            ports: Port mappings
            working_dir: Working directory inside container
            
        Returns:
            Running Docker Container object
        """
        container_kwargs = {
            "image": image.id,
            "detach": True,
            "working_dir": working_dir,
            "stdout": True,
            "stderr": True,
            "remove": False
        }
        
        if ports:
            container_kwargs["ports"] = ports
        
        container = self.client.containers.run(**container_kwargs)
        
        # Wait a moment for app to start
        import time
        time.sleep(3)
        
        return container
    
    def get_application_ports(self, repo_path: Path, language: str) -> Optional[Dict[str, int]]:
        """
        Detect common ports the application might use.
        
        Args:
            repo_path: Path to the repository
            language: Project language
            
        Returns:
            Dictionary of port mappings or None
        """
        repo_path = Path(repo_path)
        ports = {}
        
        # Common default ports
        default_ports = {
            "python": [5000, 8000, 8080, 3000],
            "node": [3000, 5000, 8000, 8080]
        }
        
        # Try to detect port from code
        for file_path in repo_path.rglob("*.py"):
            if ".git" not in str(file_path):
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    import re
                    # Look for port assignments
                    port_matches = re.findall(r'port\s*[=:]\s*(\d+)', content, re.IGNORECASE)
                    if port_matches:
                        port = int(port_matches[0])
                        ports[f"{port}/tcp"] = port
                        return ports
                except:
                    pass
        
        for file_path in repo_path.rglob("*.js"):
            if ".git" not in str(file_path):
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    import re
                    port_matches = re.findall(r'listen\s*\([^,]*,\s*(\d+)', content, re.IGNORECASE)
                    if port_matches:
                        port = int(port_matches[0])
                        ports[f"{port}/tcp"] = port
                        return ports
                except:
                    pass
        
        # Use default ports if nothing detected
        if language in default_ports:
            for port in default_ports[language]:
                ports[f"{port}/tcp"] = port
                return ports  # Return first port mapping
        
        return None
    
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

