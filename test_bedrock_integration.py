#!/usr/bin/env python3
"""
Test script for AWS Bedrock integration with SWE-agent
This script verifies that the Bedrock models are properly integrated.
"""

import sys
import os
import json
from pathlib import Path

# Add the project root to Python path
sys.path.insert(0, str(Path(__file__).parent))

def test_bedrock_model_import():
    """Test that Bedrock models can be imported"""
    print("Testing Bedrock model imports...")
    try:
        from sweagent.agent.bedrock_models import BedrockModel, BedrockModelConfig, MODEL_ID_MAPPINGS
        print("✓ Successfully imported BedrockModel and BedrockModelConfig")
        print(f"✓ Found {len(MODEL_ID_MAPPINGS)} model mappings")
        return True
    except ImportError as e:
        print(f"✗ Failed to import Bedrock models: {e}")
        return False

def test_model_mappings():
    """Test that all expected model mappings are present"""
    print("\nTesting model mappings...")
    from sweagent.agent.bedrock_models import MODEL_ID_MAPPINGS
    
    expected_models = [
        "bedrock-claude-opus-4.1",
        "bedrock-claude-opus-4",
        "bedrock-claude-sonnet-4",
        "bedrock-claude-sonnet-4-1m",
        "bedrock-claude-3-5-sonnet",
        "bedrock-nova-pro",
        "bedrock-nova-lite",
        "bedrock-llama-3-3-70b",
    ]
    
    all_present = True
    for model_name in expected_models:
        if model_name in MODEL_ID_MAPPINGS:
            print(f"✓ {model_name} -> {MODEL_ID_MAPPINGS[model_name]}")
        else:
            print(f"✗ Missing mapping for {model_name}")
            all_present = False
    
    return all_present

def test_bedrock_model_creation():
    """Test that BedrockModel can be instantiated"""
    print("\nTesting BedrockModel instantiation...")
    try:
        from sweagent.agent.bedrock_models import BedrockModel, BedrockModelConfig
        from sweagent.tools.tools import ToolConfig
        
        # Create a test config
        config = BedrockModelConfig(
            name="bedrock-claude-sonnet-4",
            region_name="us-east-1",
            temperature=1.0,
            max_tokens=4096
        )
        
        # Create a minimal tool config
        tools = ToolConfig()
        
        # Try to instantiate the model
        model = BedrockModel(config, tools)
        print(f"✓ Successfully created BedrockModel with model_id: {model.model_id}")
        print(f"✓ Model family detected as: {model.model_family}")
        
        return True
    except Exception as e:
        print(f"✗ Failed to create BedrockModel: {e}")
        return False

def test_model_integration():
    """Test that Bedrock models are integrated into get_model function"""
    print("\nTesting model integration...")
    try:
        from sweagent.agent.models import get_model
        from sweagent.agent.bedrock_models import BedrockModelConfig
        from sweagent.tools.tools import ToolConfig
        
        # Test various Bedrock model names
        test_models = [
            "bedrock-claude-sonnet-4",
            "bedrock-nova-pro",
            "bedrock-llama-3-3-70b"
        ]
        
        tools = ToolConfig()
        
        for model_name in test_models:
            config = BedrockModelConfig(name=model_name)
            model = get_model(config, tools)
            
            from sweagent.agent.bedrock_models import BedrockModel
            if isinstance(model, BedrockModel):
                print(f"✓ {model_name} correctly returns BedrockModel instance")
            else:
                print(f"✗ {model_name} returned {type(model)} instead of BedrockModel")
                return False
        
        return True
    except Exception as e:
        print(f"✗ Failed model integration test: {e}")
        return False

def test_config_files():
    """Test that config files exist and are valid YAML"""
    print("\nTesting config files...")
    import yaml
    
    config_files = [
        "config/bedrock_claude_sonnet.yaml",
        "config/bedrock_claude_opus.yaml",
        "config/bedrock_claude_haiku.yaml",
        "config/bedrock_example.yaml"
    ]
    
    all_valid = True
    for config_file in config_files:
        config_path = Path(config_file)
        if config_path.exists():
            try:
                with open(config_path) as f:
                    config = yaml.safe_load(f)
                
                # Check for required fields
                if "agent" in config and "model" in config["agent"]:
                    model_name = config["agent"]["model"].get("name", "")
                    print(f"✓ {config_file}: Valid YAML with model '{model_name}'")
                else:
                    print(f"✗ {config_file}: Missing agent.model configuration")
                    all_valid = False
            except yaml.YAMLError as e:
                print(f"✗ {config_file}: Invalid YAML - {e}")
                all_valid = False
        else:
            print(f"✗ {config_file}: File not found")
            all_valid = False
    
    return all_valid

def main():
    """Run all tests"""
    print("=" * 60)
    print("AWS Bedrock Integration Test Suite")
    print("=" * 60)
    
    tests = [
        ("Import Test", test_bedrock_model_import),
        ("Model Mappings", test_model_mappings),
        ("Model Creation", test_bedrock_model_creation),
        ("Model Integration", test_model_integration),
        ("Config Files", test_config_files),
    ]
    
    results = []
    for test_name, test_func in tests:
        try:
            success = test_func()
            results.append((test_name, success))
        except Exception as e:
            print(f"\n✗ {test_name} failed with exception: {e}")
            results.append((test_name, False))
    
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    all_passed = True
    for test_name, success in results:
        status = "✓ PASSED" if success else "✗ FAILED"
        print(f"{test_name}: {status}")
        if not success:
            all_passed = False
    
    print("=" * 60)
    if all_passed:
        print("✓ All tests passed! Bedrock integration is working.")
    else:
        print("✗ Some tests failed. Please check the errors above.")
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())