# AWS Setup Guide for SWE-Agent with Bedrock & Fargate

## 1. AWS Credentials Setup

### Method 1: Environment Variables (Recommended for local testing)
```bash
export AWS_ACCESS_KEY_ID=your_access_key_here
export AWS_SECRET_ACCESS_KEY=your_secret_key_here
export AWS_DEFAULT_REGION=us-east-1
```

### Method 2: AWS CLI Configuration
```bash
# Install AWS CLI if not already installed
brew install awscli  # macOS
# or
pip install awscli

# Configure credentials
aws configure
# Enter:
# AWS Access Key ID: your_access_key_here
# AWS Secret Access Key: your_secret_key_here
# Default region name: us-east-1
# Default output format: json
```

### Method 3: .env File (Recommended for development)
Create a `.env` file in your project root:
```bash
# /Users/imperfecto/MrGeek/.env
AWS_ACCESS_KEY_ID=your_access_key_here
AWS_SECRET_ACCESS_KEY=your_secret_key_here
AWS_DEFAULT_REGION=us-east-1
```

### Method 4: AWS Profile
```bash
# Create a profile in ~/.aws/credentials
[swe-agent]
aws_access_key_id = your_access_key_here
aws_secret_access_key = your_secret_key_here
region = us-east-1

# Use the profile
export AWS_PROFILE=swe-agent
```

## 2. Required AWS Permissions

### For Bedrock Access
Your IAM user/role needs these permissions:
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "bedrock:InvokeModel",
                "bedrock:InvokeModelWithResponseStream"
            ],
            "Resource": [
                "arn:aws:bedrock:*:*:model/anthropic.claude*",
                "arn:aws:bedrock:*:*:model/amazon.nova*",
                "arn:aws:bedrock:*:*:model/meta.llama*"
            ]
        }
    ]
}
```

### For Fargate Deployment
Additional permissions needed:
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ecs:CreateCluster",
                "ecs:RegisterTaskDefinition",
                "ecs:RunTask",
                "ecs:DescribeTasks",
                "ecs:StopTask",
                "ecs:DescribeClusters",
                "ecs:ListTasks",
                "iam:GetRole",
                "iam:CreateRole",
                "iam:AttachRolePolicy",
                "iam:PassRole",
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:PutLogEvents",
                "ec2:DescribeVpcs",
                "ec2:DescribeSubnets",
                "ec2:DescribeSecurityGroups",
                "ec2:CreateSecurityGroup",
                "ec2:AuthorizeSecurityGroupIngress"
            ],
            "Resource": "*"
        }
    ]
}
```

## 3. Quick Setup Script

Run this script to check your AWS setup:
```bash
#!/bin/bash
# Save as check_aws_setup.sh

echo "Checking AWS Configuration..."

# Check AWS CLI
if command -v aws &> /dev/null; then
    echo "✓ AWS CLI installed"
else
    echo "✗ AWS CLI not found. Install with: pip install awscli"
fi

# Check credentials
if aws sts get-caller-identity &> /dev/null; then
    echo "✓ AWS credentials configured"
    aws sts get-caller-identity
else
    echo "✗ AWS credentials not configured"
fi

# Check Bedrock access
echo "Checking Bedrock access..."
aws bedrock list-foundation-models --region us-east-1 --query "modelSummaries[?contains(modelId, 'claude')].modelId" 2>/dev/null
if [ $? -eq 0 ]; then
    echo "✓ Bedrock access confirmed"
else
    echo "✗ Cannot access Bedrock. Check permissions or region"
fi

# Check default region
if [ -n "$AWS_DEFAULT_REGION" ]; then
    echo "✓ AWS_DEFAULT_REGION set to: $AWS_DEFAULT_REGION"
else
    echo "⚠ AWS_DEFAULT_REGION not set. Setting to us-east-1"
    export AWS_DEFAULT_REGION=us-east-1
fi
```

## 4. Testing Your Setup

### Test Bedrock Connection
```bash
python3 test_bedrock_integration.py
```

### Test with Local Docker
```bash
sweagent run --config config/bedrock_claude_sonnet.yaml \
  --env.repo.github_url=https://github.com/InferenceOverload/CPSYS \
  --problem_statement.github_url=https://github.com/InferenceOverload/CPSYS/issues/1
```

## 5. Troubleshooting

### Error: "You must specify a region"
```bash
export AWS_DEFAULT_REGION=us-east-1
```

### Error: "Unable to locate credentials"
Check that one of the credential methods above is properly configured.

### Error: "Access denied to model"
1. Check that your AWS account has access to Bedrock
2. Some models require explicit access request in AWS Console
3. Go to AWS Console → Bedrock → Model access → Request access

### Error: "Docker not found"
For local testing, install Docker Desktop or use cloud deployment (Fargate/Modal)

## 6. Cost Considerations

- **Bedrock**: Pay per token (see pricing in bedrock_models.py)
- **Fargate**: Pay per vCPU/hour and GB/hour
- **Set cost limits** in your config files to avoid surprises

## Next Steps

1. Set up your AWS credentials using one of the methods above
2. Run the check script to verify setup
3. For Fargate deployment, run the infrastructure setup script (see aws_fargate_setup.sh)
4. Start using SWE-agent with Bedrock!