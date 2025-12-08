"""
Phase 1: Input & Retrieval Module
RepoManager class for cloning GitHub repositories and analyzing their structure.
"""

import os
import shutil
import stat
import time
from pathlib import Path
from typing import Optional, Literal
import git
from git.exc import GitCommandError, InvalidGitRepositoryError


class RepoManager:
    """
    Manages GitHub repository cloning and initial analysis.
    
    Handles:
    - Cloning repositories from GitHub URLs
    - Generating file tree structures
    - Detecting project language/type
    """
    
    def __init__(self, temp_dir: str = "./temp_repo"):
        """
        Initialize RepoManager with a temporary directory path.
        
        Args:
            temp_dir: Path to temporary directory for cloning repositories
        """
        self.temp_dir = Path(temp_dir)
        self.repo_path: Optional[Path] = None
        self.repo: Optional[git.Repo] = None
    
    @staticmethod
    def _remove_readonly(func, path, exc_info):
        """
        Helper function to handle readonly files on Windows.
        Changes file permissions and retries deletion.
        """
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            # If we still can't delete, just pass - it will be retried
            pass
    
    @staticmethod
    def _force_remove_directory(directory: Path, max_retries: int = 3, retry_delay: float = 0.5) -> bool:
        """
        Forcefully remove a directory with retry logic for Windows file locking issues.
        
        Args:
            directory: Path to directory to remove
            max_retries: Maximum number of retry attempts
            retry_delay: Delay between retries in seconds
            
        Returns:
            True if deletion succeeded, False otherwise
        """
        if not directory.exists():
            return True
        
        # Close any open git repository handles first
        try:
            # Try to close git repository if it exists
            git_dir = directory / '.git'
            if git_dir.exists():
                # On Windows, git operations can leave file handles open
                # Give the system a moment to release them
                time.sleep(0.1)
        except Exception:
            pass
        
        for attempt in range(max_retries):
            try:
                # Make all files writable first
                for root, dirs, files in os.walk(directory):
                    for d in dirs:
                        try:
                            os.chmod(os.path.join(root, d), stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                        except Exception:
                            pass
                    for f in files:
                        try:
                            os.chmod(os.path.join(root, f), stat.S_IWRITE | stat.S_IREAD)
                        except Exception:
                            pass
                
                # Try to remove the directory
                shutil.rmtree(directory, onerror=RepoManager._remove_readonly)
                return True
                
            except (OSError, PermissionError) as e:
                if attempt < max_retries - 1:
                    # Wait before retrying
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    # Last attempt failed, return False
                    return False
            except Exception:
                # Other exceptions, try again
                if attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    return False
        
        return False
    
    def clone_repo(self, github_url: str) -> Path:
        """
        Clone a GitHub repository to the temporary directory.
        
        Args:
            github_url: GitHub repository URL (e.g., "https://github.com/user/repo.git")
            
        Returns:
            Path to the cloned repository
            
        Raises:
            GitCommandError: If cloning fails
            ValueError: If URL is invalid or empty
        """
        if not github_url or not isinstance(github_url, str):
            raise ValueError("GitHub URL must be a non-empty string")
        
        # Ensure URL ends with .git or add it
        if not github_url.endswith('.git'):
            if github_url.endswith('/'):
                github_url = github_url.rstrip('/') + '.git'
            else:
                github_url = github_url + '.git'
        
        # Clean up existing temp directory if it exists
        if self.temp_dir.exists():
            if not self._force_remove_directory(self.temp_dir):
                # If we can't delete it, git clone will fail
                raise RuntimeError(
                    f"Failed to clean up existing temp directory: {self.temp_dir}\n"
                    f"Some files may be locked. Please manually delete the directory and try again.\n"
                    f"Directory location: {self.temp_dir.absolute()}"
                )
        
        try:
            # Clone the repository
            self.repo = git.Repo.clone_from(github_url, str(self.temp_dir))
            self.repo_path = self.temp_dir
            
            return self.repo_path
            
        except GitCommandError as e:
            # Check if error is due to directory existing
            if self.temp_dir.exists():
                raise GitCommandError(
                    f"Failed to clone repository from {github_url}: {e}\n"
                    f"The target directory {self.temp_dir} may still exist. "
                    f"Please manually delete it and try again."
                )
            raise GitCommandError(f"Failed to clone repository from {github_url}: {e}")
        except Exception as e:
            raise RuntimeError(f"Unexpected error during cloning: {e}")
    
    def scout(self, max_depth: int = 5) -> str:
        """
        Scan the cloned repository and return a file tree string.
        
        Args:
            max_depth: Maximum directory depth to traverse (default: 5)
            
        Returns:
            String representation of the file tree (excluding .git folders)
            
        Raises:
            RuntimeError: If no repository has been cloned yet
        """
        if self.repo_path is None or not self.repo_path.exists():
            raise RuntimeError("No repository cloned. Call clone_repo() first.")
        
        tree_lines: list[str] = []
        
        def build_tree(directory: Path, prefix: str = "", depth: int = 0):
            """Recursively build tree structure."""
            if depth > max_depth:
                return
            
            # Skip .git directories
            if directory.name == '.git':
                return
            
            try:
                entries = sorted(
                    [e for e in directory.iterdir() if e.name != '.git'],
                    key=lambda x: (x.is_file(), x.name.lower())
                )
                
                for i, entry in enumerate(entries):
                    is_last = i == len(entries) - 1
                    current_prefix = "└── " if is_last else "├── "
                    tree_lines.append(f"{prefix}{current_prefix}{entry.name}")
                    
                    if entry.is_dir():
                        extension = "    " if is_last else "│   "
                        build_tree(entry, prefix + extension, depth + 1)
                        
            except PermissionError:
                # Skip directories we can't access
                pass
        
        # Start building tree from root
        tree_lines.append(str(self.repo_path.name) + "/")
        build_tree(self.repo_path, "", 0)
        
        return "\n".join(tree_lines)
    
    def detect_language(self) -> Literal["python", "node", "unknown"]:
        """
        Detect the project language based on common dependency files and file extensions.
        
        Returns:
            "python" if Python indicators are found
            "node" if Node.js indicators are found
            "unknown" otherwise
            
        Raises:
            RuntimeError: If no repository has been cloned yet
        """
        if self.repo_path is None or not self.repo_path.exists():
            raise RuntimeError("No repository cloned. Call clone_repo() first.")
        
        # Check for Python indicators (in order of specificity)
        python_indicators = [
            "requirements.txt",
            "setup.py",
            "pyproject.toml",
            "Pipfile",
            "setup.cfg",
        ]
        
        for indicator in python_indicators:
            if (self.repo_path / indicator).exists():
                return "python"
        
        # Check for .py files in the repository
        try:
            for py_file in self.repo_path.rglob("*.py"):
                # Skip .git directory
                if ".git" not in str(py_file):
                    return "python"
        except (PermissionError, OSError):
            pass
        
        # Check for Node.js indicators
        node_indicators = [
            "package.json",
            "package-lock.json",
            "yarn.lock",
            "pnpm-lock.yaml",
        ]
        
        for indicator in node_indicators:
            if (self.repo_path / indicator).exists():
                return "node"
        
        # Check for .js, .ts, .jsx, .tsx files
        try:
            for js_file in self.repo_path.rglob("*.*"):
                if ".git" not in str(js_file):
                    ext = js_file.suffix.lower()
                    if ext in [".js", ".ts", ".jsx", ".tsx", ".mjs"]:
                        return "node"
        except (PermissionError, OSError):
            pass
        
        return "unknown"
    
    def get_code_samples(self, max_chars: int = 5000) -> str:
        """
        Extract code samples from main files in the repository.
        
        Args:
            max_chars: Maximum number of characters to extract
            
        Returns:
            String containing code samples from main files
        """
        if self.repo_path is None or not self.repo_path.exists():
            raise RuntimeError("No repository cloned. Call clone_repo() first.")
        
        code_samples = []
        total_chars = 0
        
        # Priority order for files to read
        priority_files = [
            "main.py", "app.py", "server.py", "index.js", "server.js",
            "app.js", "index.py", "run.py", "__main__.py"
        ]
        
        # First, try priority files
        for filename in priority_files:
            file_path = self.repo_path / filename
            if file_path.exists() and file_path.is_file():
                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    code_samples.append(f"=== {filename} ===\n{content}\n\n")
                    total_chars += len(content)
                    if total_chars >= max_chars:
                        break
                except Exception:
                    pass
        
        # If we haven't reached max, look for other Python/JS files in root
        if total_chars < max_chars:
            try:
                for file_path in self.repo_path.iterdir():
                    if file_path.is_file() and ".git" not in str(file_path):
                        ext = file_path.suffix.lower()
                        if ext in [".py", ".js", ".ts", ".jsx", ".tsx"]:
                            if file_path.name not in [f.name for f in self.repo_path.glob("*") if f.name in priority_files]:
                                try:
                                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                                    if len(content) + total_chars <= max_chars:
                                        code_samples.append(f"=== {file_path.name} ===\n{content}\n\n")
                                        total_chars += len(content)
                                    else:
                                        # Add partial content
                                        remaining = max_chars - total_chars
                                        code_samples.append(f"=== {file_path.name} (partial) ===\n{content[:remaining]}\n\n")
                                        break
                                except Exception:
                                    pass
            except Exception:
                pass
        
        return "".join(code_samples)
    
    def cleanup(self) -> None:
        """
        Clean up the temporary repository directory.
        Uses robust deletion with retries to handle Windows file locking.
        """
        if self.temp_dir.exists():
            # Close git repository handle if it exists
            if self.repo is not None:
                try:
                    # Close any open file handles
                    self.repo.close()
                except Exception:
                    pass
                self.repo = None
            
            # Try to remove directory with retry logic
            if not self._force_remove_directory(self.temp_dir):
                # If deletion fails, don't raise an error - just log a warning
                # This prevents the cleanup from crashing the entire program
                print(f"⚠ Warning: Could not fully delete {self.temp_dir}. Some files may be locked.")
                print("  You may need to manually delete this directory later.")
            else:
                self.repo_path = None
    
    def __enter__(self):
        """Context manager entry."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - cleanup on exit."""
        self.cleanup()


if __name__ == "__main__":
    # Example usage
    manager = RepoManager()
    
    try:
        # Test with a sample repository
        test_url = "https://github.com/octocat/Hello-World.git"
        print(f"Cloning repository: {test_url}")
        repo_path = manager.clone_repo(test_url)
        print(f"Repository cloned to: {repo_path}\n")
        
        # Scout the repository
        print("File tree:")
        print(manager.scout())
        print()
        
        # Detect language
        language = manager.detect_language()
        print(f"Detected language: {language}")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        manager.cleanup()

