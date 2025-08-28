#!/bin/bash

# AWS Fargate Infrastructure Setup for SWE-Agent
# This script sets up the necessary AWS resources for running SWE-agent on Fargate

set -e

# Configuration
REGION=${AWS_DEFAULT_REGION:-us-east-1}
CLUSTER_NAME="swe-agent-cluster"
EXECUTION_ROLE_NAME="swe-agent-execution-role"
TASK_ROLE_NAME="swe-agent-task-role"
LOG_GROUP="/ecs/swe-agent"
SECURITY_GROUP_NAME="swe-agent-sg"

echo "Setting up AWS Fargate infrastructure for SWE-Agent..."
echo "Region: $REGION"

# Check AWS CLI is configured
if ! aws sts get-caller-identity &> /dev/null; then
    echo "Error: AWS credentials not configured. Please run 'aws configure' first."
    exit 1
fi

# 1. Create ECS Cluster
echo "Creating ECS cluster: $CLUSTER_NAME"
aws ecs create-cluster --cluster-name $CLUSTER_NAME --region $REGION 2>/dev/null || echo "Cluster already exists"

# 2. Create CloudWatch Log Group
echo "Creating CloudWatch log group: $LOG_GROUP"
aws logs create-log-group --log-group-name $LOG_GROUP --region $REGION 2>/dev/null || echo "Log group already exists"

# 3. Create IAM Execution Role for Fargate
echo "Creating IAM execution role: $EXECUTION_ROLE_NAME"
cat > /tmp/trust-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "ecs-tasks.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
EOF

aws iam create-role \
    --role-name $EXECUTION_ROLE_NAME \
    --assume-role-policy-document file:///tmp/trust-policy.json \
    --region $REGION 2>/dev/null || echo "Execution role already exists"

# Attach policies to execution role
aws iam attach-role-policy \
    --role-name $EXECUTION_ROLE_NAME \
    --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy \
    2>/dev/null || echo "Policy already attached"

# 4. Create IAM Task Role (for Bedrock access)
echo "Creating IAM task role: $TASK_ROLE_NAME"
aws iam create-role \
    --role-name $TASK_ROLE_NAME \
    --assume-role-policy-document file:///tmp/trust-policy.json \
    --region $REGION 2>/dev/null || echo "Task role already exists"

# Create Bedrock access policy
cat > /tmp/bedrock-policy.json <<EOF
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
                "arn:aws:bedrock:*:*:model/meta.llama*",
                "arn:aws:bedrock:*:*:model/ai21.*",
                "arn:aws:bedrock:*:*:model/mistral.*",
                "arn:aws:bedrock:*:*:model/cohere.*"
            ]
        }
    ]
}
EOF

# Create and attach the policy
POLICY_ARN=$(aws iam create-policy \
    --policy-name swe-agent-bedrock-policy \
    --policy-document file:///tmp/bedrock-policy.json \
    --query 'Policy.Arn' \
    --output text 2>/dev/null) || POLICY_ARN=$(aws iam list-policies --query "Policies[?PolicyName=='swe-agent-bedrock-policy'].Arn | [0]" --output text)

aws iam attach-role-policy \
    --role-name $TASK_ROLE_NAME \
    --policy-arn $POLICY_ARN \
    2>/dev/null || echo "Bedrock policy already attached"

# 5. Get Default VPC and Subnets
echo "Getting default VPC and subnets..."
VPC_ID=$(aws ec2 describe-vpcs --filters "Name=is-default,Values=true" --query "Vpcs[0].VpcId" --output text --region $REGION)
SUBNET_IDS=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" --query "Subnets[*].SubnetId" --output text --region $REGION | tr '\t' ',')

echo "VPC ID: $VPC_ID"
echo "Subnet IDs: $SUBNET_IDS"

# 6. Create Security Group
echo "Creating security group: $SECURITY_GROUP_NAME"
SG_ID=$(aws ec2 create-security-group \
    --group-name $SECURITY_GROUP_NAME \
    --description "Security group for SWE-Agent Fargate tasks" \
    --vpc-id $VPC_ID \
    --query 'GroupId' \
    --output text \
    --region $REGION 2>/dev/null) || SG_ID=$(aws ec2 describe-security-groups --filters "Name=group-name,Values=$SECURITY_GROUP_NAME" --query "SecurityGroups[0].GroupId" --output text --region $REGION)

# Allow outbound traffic (for accessing Bedrock and pulling images)
aws ec2 authorize-security-group-egress \
    --group-id $SG_ID \
    --protocol all \
    --cidr 0.0.0.0/0 \
    --region $REGION 2>/dev/null || echo "Egress rule already exists"

echo "Security Group ID: $SG_ID"

# 7. Update Fargate configuration file
echo "Updating Fargate configuration..."
cat > config/bedrock_fargate_configured.yaml <<EOF
# AWS Bedrock + Fargate Configuration (Auto-configured)
# Generated on $(date)

agent:
  model:
    name: bedrock-claude-sonnet-4
    region_name: $REGION
    temperature: 1.0
    max_tokens: 4096
    thinking_mode: instant
    per_instance_cost_limit: 5.0
    total_cost_limit: 50.0
    completion_kwargs:
      top_p: 0.95

env:
  deployment:
    type: fargate
    image: python:3.11
    cluster_name: $CLUSTER_NAME
    execution_role_prefix: $EXECUTION_ROLE_NAME
    task_definition_prefix: swe-agent-task
    security_group_prefix: $SECURITY_GROUP_NAME
    log_group: $LOG_GROUP
    fargate_args:
      cpu: "1024"
      memory: "4096"
      region: $REGION
      subnets: "$SUBNET_IDS"
      security_groups: "$SG_ID"
EOF

# Clean up temp files
rm -f /tmp/trust-policy.json /tmp/bedrock-policy.json

echo ""
echo "✅ AWS Fargate infrastructure setup complete!"
echo ""
echo "Resources created:"
echo "- ECS Cluster: $CLUSTER_NAME"
echo "- Execution Role: $EXECUTION_ROLE_NAME"
echo "- Task Role: $TASK_ROLE_NAME"
echo "- Log Group: $LOG_GROUP"
echo "- Security Group: $SG_ID"
echo ""
echo "Configuration file created: config/bedrock_fargate_configured.yaml"
echo ""
echo "You can now run SWE-agent with:"
echo "sweagent run --config config/bedrock_fargate_configured.yaml \\"
echo "  --env.repo.github_url=<your-repo> \\"
echo "  --problem_statement.github_url=<issue-url>"