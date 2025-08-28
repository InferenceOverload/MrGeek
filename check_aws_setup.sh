#!/bin/bash

# AWS Setup Checker for SWE-Agent with Bedrock
echo "======================================"
echo "AWS Setup Checker for SWE-Agent"
echo "======================================"
echo ""

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check AWS CLI
echo "1. Checking AWS CLI..."
if command -v aws &> /dev/null; then
    echo -e "${GREEN}✓${NC} AWS CLI installed ($(aws --version 2>&1 | cut -d' ' -f1))"
else
    echo -e "${RED}✗${NC} AWS CLI not found. Install with: pip install awscli"
    echo "  or: brew install awscli (macOS)"
fi
echo ""

# Check credentials
echo "2. Checking AWS Credentials..."
if aws sts get-caller-identity &> /dev/null; then
    echo -e "${GREEN}✓${NC} AWS credentials configured"
    ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
    USER_ARN=$(aws sts get-caller-identity --query Arn --output text)
    echo "  Account ID: $ACCOUNT_ID"
    echo "  User/Role: $USER_ARN"
else
    echo -e "${RED}✗${NC} AWS credentials not configured"
    echo "  Configure with: aws configure"
    echo "  Or set environment variables:"
    echo "    export AWS_ACCESS_KEY_ID=your_key"
    echo "    export AWS_SECRET_ACCESS_KEY=your_secret"
fi
echo ""

# Check region
echo "3. Checking AWS Region..."
if [ -n "$AWS_DEFAULT_REGION" ]; then
    echo -e "${GREEN}✓${NC} AWS_DEFAULT_REGION: $AWS_DEFAULT_REGION"
elif [ -n "$AWS_REGION" ]; then
    echo -e "${GREEN}✓${NC} AWS_REGION: $AWS_REGION"
else
    REGION=$(aws configure get region 2>/dev/null)
    if [ -n "$REGION" ]; then
        echo -e "${GREEN}✓${NC} Region configured in AWS CLI: $REGION"
    else
        echo -e "${YELLOW}⚠${NC} No default region set"
        echo "  Set with: export AWS_DEFAULT_REGION=us-east-1"
    fi
fi
echo ""

# Check Bedrock access
echo "4. Checking AWS Bedrock Access..."
REGION=${AWS_DEFAULT_REGION:-${AWS_REGION:-us-east-1}}
echo "  Testing in region: $REGION"

# List available Claude models
CLAUDE_MODELS=$(aws bedrock list-foundation-models --region $REGION --query "modelSummaries[?contains(modelId, 'claude')].modelId" --output json 2>/dev/null)
if [ $? -eq 0 ] && [ "$CLAUDE_MODELS" != "[]" ]; then
    echo -e "${GREEN}✓${NC} Bedrock access confirmed"
    echo "  Available Claude models:"
    echo "$CLAUDE_MODELS" | python3 -m json.tool | grep '"' | sed 's/.*"\(.*\)".*/    - \1/'
else
    echo -e "${RED}✗${NC} Cannot access Bedrock models"
    echo "  Possible issues:"
    echo "    1. Bedrock not available in region $REGION"
    echo "    2. No permissions to access Bedrock"
    echo "    3. Models not enabled in your account"
    echo ""
    echo "  To fix:"
    echo "    1. Go to AWS Console → Bedrock → Model access"
    echo "    2. Request access to Claude models"
    echo "    3. Check IAM permissions"
fi
echo ""

# Check Docker (for local deployment)
echo "5. Checking Docker (for local deployment)..."
if command -v docker &> /dev/null; then
    if docker ps &> /dev/null; then
        echo -e "${GREEN}✓${NC} Docker installed and running"
    else
        echo -e "${YELLOW}⚠${NC} Docker installed but not running"
        echo "  Start Docker Desktop or Docker daemon"
    fi
else
    echo -e "${YELLOW}⚠${NC} Docker not found"
    echo "  For local testing, install Docker Desktop"
    echo "  Or use cloud deployment (Fargate/Modal)"
fi
echo ""

# Check Python packages
echo "6. Checking Required Python Packages..."
if python3 -c "import boto3" 2>/dev/null; then
    echo -e "${GREEN}✓${NC} boto3 installed"
else
    echo -e "${RED}✗${NC} boto3 not installed"
    echo "  Install with: pip install boto3"
fi

if python3 -c "import botocore" 2>/dev/null; then
    echo -e "${GREEN}✓${NC} botocore installed"
else
    echo -e "${RED}✗${NC} botocore not installed"
    echo "  Install with: pip install botocore"
fi
echo ""

# Summary
echo "======================================"
echo "Summary"
echo "======================================"

if aws sts get-caller-identity &> /dev/null && [ -n "$CLAUDE_MODELS" ] && [ "$CLAUDE_MODELS" != "[]" ]; then
    echo -e "${GREEN}✓${NC} Your AWS setup is ready for SWE-Agent with Bedrock!"
    echo ""
    echo "Next steps:"
    echo "1. Run the Bedrock integration test:"
    echo "   python3 test_bedrock_integration.py"
    echo ""
    echo "2. For local deployment (requires Docker):"
    echo "   sweagent run --config config/bedrock_claude_sonnet.yaml \\"
    echo "     --env.repo.github_url=<repo> --problem_statement.github_url=<issue>"
    echo ""
    echo "3. For Fargate deployment (no Docker needed):"
    echo "   bash aws_fargate_setup.sh  # Run once to set up infrastructure"
    echo "   sweagent run --config config/bedrock_fargate_configured.yaml \\"
    echo "     --env.repo.github_url=<repo> --problem_statement.github_url=<issue>"
else
    echo -e "${YELLOW}⚠${NC} Some setup steps are incomplete. Please review the issues above."
fi