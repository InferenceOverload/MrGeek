#!/usr/bin/env python3
"""
Example script showing how to use SWE-agent with AWS Bedrock models.
"""

import os
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sweagent.agent.bedrock_models import BedrockClaudeModel, BedrockModelConfig
from sweagent.tools.tools import ToolConfig
from sweagent.types import History

def basic_example():
    """Basic example of using Bedrock Claude model"""
    print("Basic Bedrock Model Example")
    print("-" * 40)
    
    # Create tool configuration (empty for this example)
    tools = ToolConfig(commands=[])
    
    # Create Bedrock model configuration
    config = BedrockModelConfig(
        name="bedrock-claude-3-5-sonnet",
        model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        region_name="us-east-1",  # Change to your preferred region
        temperature=0.7,
        max_tokens=1024,
        per_instance_cost_limit=1.0
    )
    
    # Initialize the model
    model = BedrockClaudeModel(config, tools)
    
    # Create a simple conversation history
    history: History = [
        {"role": "system", "content": "You are a helpful coding assistant."},
        {"role": "user", "content": "Write a Python function to calculate fibonacci numbers."}
    ]
    
    # Query the model
    print("Sending query to Bedrock...")
    try:
        response = model.query(history)
        print(f"\nResponse: {response.get('message', 'No response')}")
        print(f"Stop reason: {response.get('stop_reason', 'unknown')}")
        print(f"\nModel stats:")
        print(f"  API calls: {model.stats.api_calls}")
        print(f"  Tokens sent: {model.stats.tokens_sent}")
        print(f"  Tokens received: {model.stats.tokens_received}")
        print(f"  Total cost: ${model.stats.instance_cost:.4f}")
    except Exception as e:
        print(f"Error: {e}")

def model_comparison_example():
    """Example comparing different Bedrock models"""
    print("\nModel Comparison Example")
    print("-" * 40)
    
    tools = ToolConfig(commands=[])
    
    # Define models to compare
    models = [
        {
            "name": "bedrock-claude-3-haiku",
            "model_id": "anthropic.claude-3-haiku-20240307-v1:0",
            "description": "Fast and cost-effective"
        },
        {
            "name": "bedrock-claude-3-5-sonnet",
            "model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0",
            "description": "Balanced performance"
        },
        {
            "name": "bedrock-claude-3-opus",
            "model_id": "anthropic.claude-3-opus-20240229-v1:0",
            "description": "Most capable"
        }
    ]
    
    test_prompt = [
        {"role": "user", "content": "What is 2+2? Give a one word answer."}
    ]
    
    for model_info in models:
        print(f"\nTesting {model_info['name']} ({model_info['description']})...")
        
        config = BedrockModelConfig(
            name=model_info["name"],
            model_id=model_info["model_id"],
            region_name="us-east-1",
            temperature=0,
            max_tokens=10
        )
        
        try:
            model = BedrockClaudeModel(config, tools)
            response = model.query(test_prompt)
            print(f"  Response: {response.get('message', 'No response')}")
            print(f"  Cost: ${model.stats.instance_cost:.6f}")
        except Exception as e:
            print(f"  Error: {e}")

def aws_credential_options():
    """Show different ways to configure AWS credentials"""
    print("\nAWS Credential Configuration Options")
    print("-" * 40)
    
    print("""
1. Environment Variables:
   export AWS_ACCESS_KEY_ID=your-access-key
   export AWS_SECRET_ACCESS_KEY=your-secret-key
   export AWS_REGION=us-east-1

2. AWS CLI Configuration:
   aws configure
   
3. IAM Role (for EC2/ECS/Lambda):
   No configuration needed - uses instance metadata

4. Explicit in Code (not recommended for production):
   config = BedrockModelConfig(
       aws_access_key_id="your-key",
       aws_secret_access_key="your-secret",
       region_name="us-east-1"
   )

5. Using AWS Profile:
   export AWS_PROFILE=your-profile-name
   
Current Configuration:
""")
    
    import boto3
    session = boto3.Session()
    credentials = session.get_credentials()
    
    if credentials:
        print(f"  ✓ Credentials found")
        print(f"  Region: {session.region_name or 'not set (will use us-east-1)'}")
    else:
        print("  ✗ No credentials configured")

def running_with_config_file():
    """Show how to run SWE-agent with Bedrock config files"""
    print("\nUsing Bedrock with SWE-agent CLI")
    print("-" * 40)
    
    print("""
To use Bedrock models with SWE-agent CLI:

1. With Claude 3.5 Sonnet (main production model):
   sweagent run --config config/bedrock_claude_sonnet.yaml \\
                --problem_statement "Fix the bug in function X"

2. With Claude 3 Haiku (fast/cheap):
   sweagent run --config config/bedrock_claude_haiku.yaml \\
                --problem_statement "Add docstrings to all functions"

3. With Claude 3 Opus (advanced reasoning):
   sweagent run --config config/bedrock_claude_opus.yaml \\
                --problem_statement "Refactor the entire module for better performance"

4. Override model settings:
   sweagent run --config config/bedrock_claude_sonnet.yaml \\
                --model.temperature 0.5 \\
                --model.max_tokens 8192 \\
                --problem_statement "Your task here"

5. Using different AWS region:
   sweagent run --config config/bedrock_claude_sonnet.yaml \\
                --model.region_name eu-west-1 \\
                --problem_statement "Your task here"
""")

def main():
    """Run all examples"""
    print("=" * 60)
    print("SWE-AGENT AWS BEDROCK EXAMPLES")
    print("=" * 60)
    
    # Show AWS credential options first
    aws_credential_options()
    
    # Show how to use with CLI
    running_with_config_file()
    
    # Only run actual model calls if credentials are available
    import boto3
    session = boto3.Session()
    if session.get_credentials():
        print("\nAttempting to run model examples...")
        print("(This will make actual API calls to AWS Bedrock)")
        
        try:
            basic_example()
            model_comparison_example()
        except Exception as e:
            print(f"\nError running examples: {e}")
            print("Make sure you have:")
            print("1. AWS credentials configured")
            print("2. Access to Bedrock service in your region")
            print("3. Access to the Claude models you're trying to use")
    else:
        print("\n⚠ Skipping model examples - no AWS credentials configured")
        print("Configure credentials first using one of the methods above")

if __name__ == "__main__":
    main()