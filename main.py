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
            print("\n[1/7] Cloning repository and analyzing structure...")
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
            print("\n[2/7] Generating Dockerfile and building Docker image...")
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
            
            # Step 4: Run application and understand its behavior
            print("\n[4/7] Running application and analyzing runtime behavior...")
            app_type = self.sandbox_manager.detect_application_type(self.repo_path)
            print(f"  Detected application type: {app_type}")
            
            runtime_logs = ""
            runtime_info = {}
            ports = None
            
            if app_type == "web_server":
                # Detect ports and run with port mapping
                ports = self.sandbox_manager.get_application_ports(self.repo_path, self.language)
                if ports:
                    print(f"  Detected ports: {list(ports.values())}")
                    print("  Starting application and testing endpoints...")
                    runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                        image,
                        ports=ports,
                        timeout=30
                    )
                    print(f"✓ Application ran for {runtime_info.get('runtime_duration', 0):.1f} seconds")
                    if runtime_info.get('http_responses'):
                        print(f"✓ Tested {len(runtime_info['http_responses'])} HTTP endpoints")
                        for url, response in list(runtime_info['http_responses'].items())[:3]:
                            print(f"  - {url}: {response.get('status_code', 'N/A')}")
                else:
                    print("  ⚠ Could not detect ports, running without port mapping...")
                    runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                        image,
                        timeout=15
                    )
            else:
                # For CLI or unknown types, just run and capture output
                print("  Running application to capture behavior...")
                runtime_logs, runtime_exit_code, runtime_info = self.sandbox_manager.run_application(
                    image,
                    timeout=15
                )
            
            print(f"✓ Captured {len(runtime_logs)} characters of runtime logs")
            if runtime_info.get('interactions'):
                print(f"✓ Performed {len(runtime_info['interactions'])} interactions")
            
            # Step 5: AI analyzes codebase and interacts as a user would
            print("\n[5/7] AI analyzing codebase and planning user interactions...")
            self.ai_agent = AIAgent()
            
            # Get code samples for AI analysis
            code_samples = self.repo_manager.get_code_samples(max_chars=5000)
            print(f"  Extracted {len(code_samples)} characters of code samples")
            
            # Determine base URL for web servers
            base_url = None
            if app_type == "web_server" and ports:
                for container_port, host_port in ports.items():
                    base_url = f"http://localhost:{host_port}"
                    break
            
            # Plan interactions
            print("  AI analyzing application and planning interactions...")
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
                        print(f"  AI Understanding: {interaction_plan['app_understanding'][:100]}...")
                    
                    if interaction_plan.get("interactions"):
                        print(f"  Planned {len(interaction_plan['interactions'])} user interactions")
                        
                        # Log planned interactions
                        for i, planned_interaction in enumerate(interaction_plan['interactions'][:10], 1):
                            interaction_type = planned_interaction.get("type", "unknown")
                            endpoint = planned_interaction.get("endpoint", "")
                            description = planned_interaction.get("description", "")
                            print(f"    [{i}] {interaction_type}: {endpoint} - {description}")
                        if len(interaction_plan['interactions']) > 10:
                            print(f"    ... and {len(interaction_plan['interactions']) - 10} more interactions")
                        
                        # Run application in background for interactions
                        interaction_container = None
                        if app_type == "web_server" and ports:
                            print("  Starting application for interaction testing...")
                            interaction_container = self.sandbox_manager.run_application_background(
                                image,
                                ports=ports
                            )
                            # Update base_url to use mapped ports
                            for container_port, host_port in ports.items():
                                base_url = f"http://localhost:{host_port}"
                                break
                        
                        # Execute the interactions
                        print("  Executing AI-planned interactions...")
                        user_interaction_results = self.ai_agent.execute_interaction_plan(
                            interaction_plan=interaction_plan,
                            base_url=base_url,
                            ports=ports,
                            container=interaction_container
                        )
                        
                        if user_interaction_results.get("interactions_performed"):
                            successful = user_interaction_results.get("successful", 0)
                            failed = user_interaction_results.get("failed", 0)
                            print(f"✓ Executed {successful + failed} interactions ({successful} successful, {failed} failed)")
                            
                            # Log failed interactions with details
                            if failed > 0:
                                print("  Failed interactions:")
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
                                            print(f"    [{failed_count}] ✗ {description or endpoint}: {error}")
                                        elif status_code:
                                            print(f"    [{failed_count}] ✗ {description or endpoint}: HTTP {status_code}")
                                        else:
                                            print(f"    [{failed_count}] ✗ {description or endpoint}: Failed")
                            
                            if user_interaction_results.get("discoveries"):
                                print(f"✓ Discovered {len(user_interaction_results['discoveries'])} features")
                    else:
                        print("  ⚠ No interactions planned by AI")
                    
                    # Perform comprehensive flow analysis
                    print("\n  Performing comprehensive application flow analysis...")
                    try:
                        flow_analysis = self.ai_agent.analyze_application_flow(
                            file_structure=file_tree,
                            code_samples=code_samples,
                            runtime_info=runtime_info,
                            user_interaction_results=user_interaction_results,
                            interaction_plan=interaction_plan,
                            logs=combined_logs if 'combined_logs' in locals() else f"{install_logs}\n\n{runtime_logs}",
                            app_type=app_type
                        )
                        
                        # Display analysis results
                        print("\n" + "=" * 60)
                        print("📊 COMPREHENSIVE APPLICATION ANALYSIS")
                        print("=" * 60)
                        
                        if flow_analysis.get("overall_flow"):
                            print("\n🔍 Overall Application Flow:")
                            print("-" * 60)
                            print(flow_analysis["overall_flow"])
                        
                        if flow_analysis.get("working_features"):
                            print("\n✅ Working Features:")
                            print("-" * 60)
                            for feature in flow_analysis["working_features"]:
                                print(f"  ✓ {feature}")
                        
                        if flow_analysis.get("broken_features"):
                            print("\n❌ Broken Features:")
                            print("-" * 60)
                            for feature in flow_analysis["broken_features"]:
                                print(f"  ✗ {feature}")
                        
                        if flow_analysis.get("root_causes"):
                            print("\n🔎 Root Cause Analysis:")
                            print("-" * 60)
                            for i, cause in enumerate(flow_analysis["root_causes"], 1):
                                print(f"\n  [{i}] Issue: {cause.get('issue', 'Unknown')}")
                                if cause.get('symptoms'):
                                    print(f"      Symptoms: {', '.join(cause['symptoms'])}")
                                if cause.get('likely_cause'):
                                    print(f"      Likely Cause: {cause['likely_cause']}")
                                if cause.get('evidence'):
                                    print(f"      Evidence: {cause['evidence'][:150]}")
                        
                        if flow_analysis.get("suggested_improvements"):
                            print("\n💡 Suggested Improvements:")
                            print("-" * 60)
                            # Sort by priority
                            priority_order = {"high": 0, "medium": 1, "low": 2}
                            sorted_improvements = sorted(
                                flow_analysis["suggested_improvements"],
                                key=lambda x: priority_order.get(x.get("priority", "low"), 2)
                            )
                            for i, improvement in enumerate(sorted_improvements, 1):
                                priority = improvement.get("priority", "unknown").upper()
                                category = improvement.get("category", "general")
                                print(f"\n  [{i}] [{priority}] {improvement.get('issue', 'Unknown issue')}")
                                print(f"      Category: {category}")
                                if improvement.get('solution'):
                                    print(f"      Solution: {improvement['solution']}")
                                if improvement.get('impact'):
                                    print(f"      Impact: {improvement['impact']}")
                        
                        if flow_analysis.get("architecture_notes"):
                            print("\n📝 Architecture Notes:")
                            print("-" * 60)
                            for note in flow_analysis["architecture_notes"]:
                                print(f"  • {note}")
                        
                        if flow_analysis.get("recommendations"):
                            print("\n🎯 Prioritized Recommendations:")
                            print("-" * 60)
                            for i, rec in enumerate(flow_analysis["recommendations"], 1):
                                print(f"  {i}. {rec}")
                        
                        print("\n" + "=" * 60)
                        print("✓ Comprehensive analysis completed")
                        print("=" * 60 + "\n")
                        
                    except Exception as e:
                        print(f"  ⚠ Failed to perform comprehensive analysis: {e}")
                        flow_analysis = {}
                except Exception as e:
                    print(f"  ⚠ Failed to plan/execute AI interactions: {e}")
                    interaction_plan = {}
                    user_interaction_results = {}
            else:
                print("  ⚠ No AI model available for interaction planning")
            
            # Step 6: Generate README with all collected information
            print("\n[6/7] Generating README with AI...")
            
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
            if flow_analysis:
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
                print("⚠ Warning: No Ollama models found. Generating basic README template instead.")
                print("  To enable AI-powered README generation, install a model:")
                print(f"    ollama pull {self.ai_agent.model}")
                print("  Or any other model: ollama pull deepseek-r1:latest, ollama pull llama3, etc.")
                readme_content = self.ai_agent.generate_basic_readme(
                    file_structure=file_tree,
                    logs=combined_logs,
                    additional_context=runtime_context
                )
                print("✓ Basic README template generated")
            elif not self.ai_agent.check_model_available():
                print(f"⚠ Warning: Model '{self.ai_agent.model}' not found, but other models are available.")
                print("  Attempting to use an available model...")
                print("  Sending request to Ollama (this may take a moment)...")
                try:
                    # Include flow analysis in runtime_info
                    runtime_info_with_analysis = {**runtime_info}
                    if flow_analysis:
                        runtime_info_with_analysis['flow_analysis'] = flow_analysis
                    
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context,
                        runtime_info=runtime_info_with_analysis
                    )
                    print("✓ README generated successfully")
                except Exception as e:
                    print(f"⚠ Failed to generate AI README: {e}")
                    print("  Falling back to basic README template...")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context
                    )
                    print("✓ Basic README template generated")
            else:
                print("  Sending request to Ollama (this may take a moment)...")
                try:
                    # Include flow analysis in runtime_info
                    runtime_info_with_analysis = {**runtime_info}
                    if flow_analysis:
                        runtime_info_with_analysis['flow_analysis'] = flow_analysis
                    
                    readme_content = self.ai_agent.generate_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context,
                        runtime_info=runtime_info_with_analysis
                    )
                    # Validate the generated content
                    if len(readme_content.strip()) < 200:
                        print(f"⚠ Warning: Generated README seems too short ({len(readme_content)} chars).")
                        print("  Falling back to basic README template...")
                        readme_content = self.ai_agent.generate_basic_readme(
                            file_structure=file_tree,
                            logs=combined_logs,
                            additional_context=runtime_context
                        )
                        print("✓ Basic README template generated")
                    else:
                        print("✓ README generated successfully")
                except Exception as e:
                    print(f"⚠ Failed to generate AI README: {e}")
                    print("  Falling back to basic README template...")
                    readme_content = self.ai_agent.generate_basic_readme(
                        file_structure=file_tree,
                        logs=combined_logs,
                        additional_context=runtime_context
                    )
                    print("✓ Basic README template generated")
            
            # Step 7: Save README
            print("\n[7/7] Saving generated README...")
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
    print("  3. Build and install dependencies in Docker")
    print("  4. Run the application and test its behavior")
    print("  5. Use AI to analyze codebase and interact as a user would")
    print("  6. Generate a README using AI based on all analysis")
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

