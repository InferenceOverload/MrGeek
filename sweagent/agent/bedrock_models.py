"""AWS Bedrock model implementation for SWE-agent with support for latest models (Aug 2025)"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from pydantic import BaseModel as PydanticBaseModel
from pydantic import ConfigDict, Field, SecretStr

from sweagent.agent.models import (
    AbstractModel,
    InstanceStats,
    RetryConfig,
    GenericAPIModelConfig,
    GLOBAL_STATS,
    GLOBAL_STATS_LOCK,
    ContextWindowExceededError,
    ContentPolicyViolationError,
    InstanceCostLimitExceededError,
    TotalCostLimitExceededError,
)
from sweagent.tools.tools import ToolConfig
from sweagent.types import History
from sweagent.utils.log import get_logger
from tenacity import (
    Retrying,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)


class BedrockModelConfig(GenericAPIModelConfig):
    """Configuration for AWS Bedrock models (Claude, Nova, Llama, etc.)"""
    
    name: str = Field(default="bedrock-claude-sonnet-4", description="Model name")
    
    # Override parent class fields with Bedrock-specific defaults
    per_instance_cost_limit: float = Field(
        default=5.0,
        description="Cost limit for every instance (task).",
    )
    
    # Bedrock doesn't use api_key, so we set it to None
    api_key: SecretStr | None = None
    
    # Allow extra fields for Bedrock-specific configuration
    model_config = ConfigDict(extra="allow")


# Model name mappings to Bedrock model IDs
MODEL_ID_MAPPINGS = {
    # Claude 4 Models (LATEST - Aug 2025) - Use inference profiles for these
    "bedrock-claude-opus-4.1": "anthropic.claude-opus-4.1-20250514-v1:0",
    "bedrock-claude-opus-4": "anthropic.claude-opus-4-20250514-v1:0",
    "bedrock-claude-sonnet-4": "arn:aws:bedrock:us-east-1:914315828739:inference-profile/us.anthropic.claude-sonnet-4-20250514-v1:0",  # Using inference profile
    "bedrock-claude-sonnet-4-1m": "anthropic.claude-sonnet-4-20250115-v1:0",
    
    # Claude 3.x Models
    "bedrock-claude-3-5-sonnet": "anthropic.claude-3-5-sonnet-20241022-v2:0",
    "bedrock-claude-3-5-haiku": "anthropic.claude-3-5-haiku-20241022-v1:0",
    "bedrock-claude-3-haiku": "anthropic.claude-3-haiku-20240307-v1:0",  # Direct invocation supported
    "bedrock-claude-3-opus": "anthropic.claude-3-opus-20240229-v1:0",
    
    # Amazon Nova Models (NEW - Dec 2024)
    "bedrock-nova-pro": "amazon.nova-pro-v1:0",
    "bedrock-nova-lite": "amazon.nova-lite-v1:0",
    "bedrock-nova-micro": "amazon.nova-micro-v1:0",
    "bedrock-nova-premier": "amazon.nova-premier-v1:0",  # Coming Q1 2025
    
    # Meta Llama 3.3 Models (LATEST)
    "bedrock-llama-3-3-70b": "meta.llama3-3-70b-instruct-v1:0",
    "bedrock-llama-3-2-90b": "meta.llama3-2-90b-instruct-v1:0",
    "bedrock-llama-3-2-11b": "meta.llama3-2-11b-instruct-v1:0",
    "bedrock-llama-3-2-3b": "meta.llama3-2-3b-instruct-v1:0",
    "bedrock-llama-3-2-1b": "meta.llama3-2-1b-instruct-v1:0",
    
    # Additional Models
    "bedrock-jamba-1-5-large": "ai21.jamba-1-5-large-v1:0",
    "bedrock-mistral-large": "mistral.mistral-large-2407-v1:0",
    "bedrock-command-r-plus": "cohere.command-r-plus-v1:0",
}

# Model ID to pricing mapping (per 1K tokens)
BEDROCK_PRICING = {
    # Claude 4 Models
    "anthropic.claude-opus-4.1-20250514-v1:0": {"input": 0.015, "output": 0.075},  # Estimated pricing
    "anthropic.claude-opus-4-20250514-v1:0": {"input": 0.015, "output": 0.075},
    "anthropic.claude-sonnet-4-20250514-v1:0": {"input": 0.003, "output": 0.015},
    "anthropic.claude-sonnet-4-20250115-v1:0": {"input": 0.003, "output": 0.015},
    
    # Claude 3.x Models
    "anthropic.claude-3-5-sonnet-20241022-v2:0": {"input": 0.003, "output": 0.015},
    "anthropic.claude-3-5-haiku-20241022-v1:0": {"input": 0.00025, "output": 0.00125},
    "anthropic.claude-3-opus-20240229-v1:0": {"input": 0.015, "output": 0.075},
    
    # Amazon Nova Models (75% cheaper than competitors)
    "amazon.nova-pro-v1:0": {"input": 0.0008, "output": 0.0032},
    "amazon.nova-lite-v1:0": {"input": 0.00018, "output": 0.0007},
    "amazon.nova-micro-v1:0": {"input": 0.000035, "output": 0.00014},
    "amazon.nova-premier-v1:0": {"input": 0.02, "output": 0.08},  # Estimated
    
    # Meta Llama Models
    "meta.llama3-3-70b-instruct-v1:0": {"input": 0.00265, "output": 0.0035},
    "meta.llama3-2-90b-instruct-v1:0": {"input": 0.0016, "output": 0.0016},
    "meta.llama3-2-11b-instruct-v1:0": {"input": 0.00016, "output": 0.00016},
    "meta.llama3-2-3b-instruct-v1:0": {"input": 0.00015, "output": 0.00015},
    "meta.llama3-2-1b-instruct-v1:0": {"input": 0.0001, "output": 0.0001},
    
    # Additional Models
    "ai21.jamba-1-5-large-v1:0": {"input": 0.0005, "output": 0.0007},
    "mistral.mistral-large-2407-v1:0": {"input": 0.002, "output": 0.006},
    "cohere.command-r-plus-v1:0": {"input": 0.0025, "output": 0.01},
}


class BedrockModel(AbstractModel):
    """AWS Bedrock model implementation supporting Claude 4, Nova, Llama, and other models"""
    
    def __init__(self, config: BedrockModelConfig, tools: ToolConfig):
        self.config: BedrockModelConfig = config
        self.tools = tools
        self.stats = InstanceStats()
        self.logger = get_logger("bedrock-model", emoji="☁️")
        self.retry_config = RetryConfig()
        
        # Extract Bedrock-specific fields from model_extra (if using extra="allow")
        extras = getattr(config, 'model_extra', {})
        
        # Get fields from extras or use defaults
        self.model_id = extras.get('model_id')
        self.region_name = extras.get('region_name', 'us-east-1')
        self.aws_access_key_id = extras.get('aws_access_key_id')
        self.aws_secret_access_key = extras.get('aws_secret_access_key')
        self.aws_session_token = extras.get('aws_session_token')
        self.max_tokens = extras.get('max_tokens', 4096)
        self.thinking_mode = extras.get('thinking_mode', 'instant')
        
        # Auto-detect model ID from name if not explicitly provided
        if self.model_id is None:
            if self.config.name in MODEL_ID_MAPPINGS:
                self.model_id = MODEL_ID_MAPPINGS[self.config.name]
                self.logger.info(f"Auto-detected model ID: {self.model_id} for {self.config.name}")
            else:
                # If not in mappings, assume the name is the model ID
                self.model_id = self.config.name
                self.logger.warning(f"Model name {self.config.name} not in mappings, using as model ID directly")
        
        # Detect model family from model ID
        self.model_family = self._detect_model_family(self.model_id)
        self.logger.info(f"Detected model family: {self.model_family}")
        
        # Set appropriate max tokens based on model
        if "claude-sonnet-4-1m" in self.config.name or "claude-sonnet-4-20250115" in self.model_id:
            # 1M context window for Claude Sonnet 4
            self.max_input_tokens = extras.get('max_input_tokens', 1000000)
            self.logger.info("Enabled 1M context window for Claude Sonnet 4")
        elif "claude" in self.model_id.lower():
            # Default context windows for Claude models
            if "opus-4" in self.model_id:
                self.max_input_tokens = extras.get('max_input_tokens', 200000)  # Claude Opus 4 
            elif "sonnet-4" in self.model_id:
                self.max_input_tokens = extras.get('max_input_tokens', 200000)  # Claude Sonnet 4 standard
            elif "3-5" in self.model_id or "3.5" in self.model_id:
                self.max_input_tokens = extras.get('max_input_tokens', 200000)  # Claude 3.5
            else:
                self.max_input_tokens = extras.get('max_input_tokens', 100000)  # Claude 3 and older
        else:
            # Default for other models
            self.max_input_tokens = extras.get('max_input_tokens', 32000)
        
        # Initialize Bedrock client
        session_kwargs = {}
        if self.aws_access_key_id:
            session_kwargs["aws_access_key_id"] = self.aws_access_key_id
        if self.aws_secret_access_key:
            if isinstance(self.aws_secret_access_key, SecretStr):
                session_kwargs["aws_secret_access_key"] = self.aws_secret_access_key.get_secret_value()
            else:
                session_kwargs["aws_secret_access_key"] = self.aws_secret_access_key
        if self.aws_session_token:
            session_kwargs["aws_session_token"] = self.aws_session_token
            
        session = boto3.Session(**session_kwargs) if session_kwargs else boto3.Session()
        self.bedrock_client = session.client(
            "bedrock-runtime",
            region_name=self.region_name
        )
        
        self.logger.info(f"Initialized Bedrock model: {self.model_id} in region {self.region_name}")
    
    def _detect_model_family(self, model_id: str) -> str:
        """Detect the model family from the model ID"""
        if "anthropic.claude" in model_id:
            return "claude"
        elif "amazon.nova" in model_id:
            return "nova"
        elif "meta.llama" in model_id:
            return "llama"
        elif "ai21.jamba" in model_id:
            return "jamba"
        elif "mistral" in model_id:
            return "mistral"
        elif "cohere" in model_id:
            return "cohere"
        else:
            return "unknown"
    
    def _prepare_request_body(self, messages: List[Dict], system_prompt: Optional[str]) -> Dict:
        """Prepare request body based on model family"""
        
        if self.model_family == "claude":
            # Claude models (including Claude 4)
            # Use inference profile format if using an inference profile ARN
            if self.model_id.startswith("arn:aws:bedrock"):
                # Inference profile format (uses snake_case)
                request_body = {
                    "anthropic_version": "bedrock-2023-05-31",
                    "messages": messages,
                    "max_tokens": self.max_tokens,
                    "temperature": self.config.temperature,
                }
            else:
                # Direct model invocation format (uses camelCase)
                request_body = {
                    "anthropicVersion": "bedrock-2023-05-31",
                    "messages": messages,
                    "maxTokens": self.max_tokens,
                    "temperature": self.config.temperature,
                }
            
            # Add Claude 4 hybrid reasoning mode support
            if "claude-4" in self.model_id or "claude-opus-4" in self.model_id or "claude-sonnet-4" in self.model_id:
                if self.thinking_mode == "extended":
                    # Enable extended thinking for complex reasoning
                    thinking_key = "thinking_mode" if self.model_id.startswith("arn:aws:bedrock") else "thinkingMode"
                    request_body[thinking_key] = "extended"
                    self.logger.info("Enabled extended thinking mode for Claude 4")
            
            if system_prompt:
                request_body["system"] = system_prompt
            
            if self.config.top_p is not None:
                top_p_key = "top_p" if self.model_id.startswith("arn:aws:bedrock") else "topP"
                request_body[top_p_key] = self.config.top_p
            
            if self.config.stop:
                stop_key = "stop_sequences" if self.model_id.startswith("arn:aws:bedrock") else "stopSequences"
                request_body[stop_key] = self.config.stop
            
            # Get tools if available
            tools = self._get_tools_schema()
            if tools:
                request_body["tools"] = tools
                
        elif self.model_family == "nova":
            # Amazon Nova models
            request_body = {
                "messages": messages,
                "max_tokens": self.max_tokens,
                "temperature": self.config.temperature,
            }
            
            if system_prompt:
                # Nova models include system prompt in messages
                request_body["messages"].insert(0, {
                    "role": "system",
                    "content": [{"type": "text", "text": system_prompt}]
                })
            
            if self.config.top_p is not None:
                request_body["top_p"] = self.config.top_p
                
        elif self.model_family == "llama":
            # Meta Llama models
            # Convert messages to Llama format
            prompt = self._format_llama_prompt(messages, system_prompt)
            request_body = {
                "prompt": prompt,
                "max_gen_len": self.max_tokens,
                "temperature": self.config.temperature,
            }
            
            if self.config.top_p is not None:
                request_body["top_p"] = self.config.top_p
                
        elif self.model_family == "mistral":
            # Mistral models
            request_body = {
                "messages": messages,
                "max_tokens": self.max_tokens,
                "temperature": self.config.temperature,
            }
            
            if system_prompt:
                request_body["messages"].insert(0, {
                    "role": "system",
                    "content": system_prompt
                })
            
            if self.config.top_p is not None:
                request_body["top_p"] = self.config.top_p
                
        else:
            # Default format (similar to Claude)
            request_body = {
                "messages": messages,
                "max_tokens": self.max_tokens,
                "temperature": self.config.temperature,
            }
            
            if system_prompt:
                request_body["system"] = system_prompt
        
        # Add any additional kwargs from config
        for key, value in self.config.completion_kwargs.items():
            if key not in request_body:
                request_body[key] = value
        
        return request_body
    
    def _format_llama_prompt(self, messages: List[Dict], system_prompt: Optional[str]) -> str:
        """Format messages for Llama models"""
        prompt = ""
        
        if system_prompt:
            prompt += f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n{system_prompt}<|eot_id|>"
        
        for msg in messages:
            role = msg["role"]
            content = msg.get("content", [])
            
            # Extract text content
            text = ""
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text += item.get("text", "")
                elif isinstance(item, str):
                    text = item
            
            prompt += f"<|start_header_id|>{role}<|end_header_id|>\n\n{text}<|eot_id|>"
        
        prompt += "<|start_header_id|>assistant<|end_header_id|>\n\n"
        return prompt
    
    def _format_messages_for_bedrock(self, history: History) -> tuple[List[Dict], Optional[str]]:
        """Convert SWE-agent history to Bedrock Claude format"""
        messages = []
        system_prompt = None
        
        for item in history:
            role = item["role"]
            content = item.get("content", "")
            
            # Handle system messages
            if role == "system":
                if system_prompt is None:
                    system_prompt = content
                else:
                    system_prompt += "\n\n" + content
                continue
            
            # Convert to Bedrock format
            bedrock_role = "user" if role == "user" else "assistant"
            
            # Handle tool responses (observations)
            if "tool_call_ids" in item:
                # This is a tool response, format it as user message with tool result
                messages.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": item["tool_call_ids"][0],
                            "content": content
                        }
                    ]
                })
            # Handle tool calls
            elif "tool_calls" in item:
                tool_uses = []
                for tool_call in item["tool_calls"]:
                    tool_uses.append({
                        "type": "tool_use",
                        "id": tool_call["id"],
                        "name": tool_call["function"]["name"],
                        "input": json.loads(tool_call["function"]["arguments"])
                    })
                
                # Add text content if present
                message_content = []
                if content:
                    message_content.append({"type": "text", "text": content})
                message_content.extend(tool_uses)
                
                messages.append({
                    "role": bedrock_role,
                    "content": message_content
                })
            # Regular text message
            else:
                messages.append({
                    "role": bedrock_role,
                    "content": [{"type": "text", "text": content}]
                })
        
        return messages, system_prompt
    
    def _get_tools_schema(self) -> List[Dict]:
        """Get tool definitions in Bedrock format"""
        tools = []
        
        for command in self.tools.commands:
            # Convert command to Bedrock tool format
            tool = {
                "name": command.name,
                "description": command.docstring or f"Execute {command.name} command",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
            
            # Add command arguments as properties
            if hasattr(command, 'arguments'):
                for arg in command.arguments:
                    tool["input_schema"]["properties"][arg.name] = {
                        "type": "string",
                        "description": getattr(arg, 'description', None) or f"Argument {arg.name}"
                    }
                    if getattr(arg, 'required', False):
                        tool["input_schema"]["required"].append(arg.name)
            
            tools.append(tool)
        
        return tools if tools else None
    
    def _parse_response(self, response_body: Dict) -> Dict:
        """Parse response based on model family"""
        
        if self.model_family == "claude":
            # Claude models response format
            input_tokens = response_body.get("usage", {}).get("inputTokens", 0)
            output_tokens = response_body.get("usage", {}).get("outputTokens", 0)
            content = response_body.get("content", [])
            
            # Handle different content types
            text_content = ""
            tool_calls = []
            thinking_blocks = []
            
            for item in content:
                if item["type"] == "text":
                    text_content += item["text"]
                elif item["type"] == "tool_use":
                    tool_calls.append({
                        "id": item["id"],
                        "function": {
                            "name": item["name"],
                            "arguments": json.dumps(item["input"])
                        },
                        "type": "function"
                    })
                elif item["type"] == "thinking" and "claude-4" in self.model_id:
                    # Claude 4 extended thinking blocks
                    thinking_blocks.append(item.get("text", ""))
            
            result = {
                "message": text_content,
                "stop_reason": response_body.get("stopReason", ""),
            }
            
            if tool_calls:
                result["tool_calls"] = tool_calls
            
            if thinking_blocks:
                result["thinking_blocks"] = thinking_blocks
                
        elif self.model_family == "nova":
            # Amazon Nova response format
            input_tokens = response_body.get("inputTextTokenCount", 0)
            output_tokens = response_body.get("outputTextTokenCount", 0)
            
            # Extract text from results
            results = response_body.get("results", [])
            text_content = ""
            if results:
                text_content = results[0].get("outputText", "")
            
            result = {
                "message": text_content,
                "stop_reason": response_body.get("stopReason", "end_turn"),
            }
            
        elif self.model_family == "llama":
            # Llama response format
            generation = response_body.get("generation", "")
            input_tokens = response_body.get("prompt_token_count", 0)
            output_tokens = response_body.get("generation_token_count", 0)
            
            result = {
                "message": generation,
                "stop_reason": response_body.get("stop_reason", "stop"),
            }
            
        elif self.model_family == "mistral":
            # Mistral response format
            outputs = response_body.get("outputs", [])
            text_content = ""
            if outputs:
                text_content = outputs[0].get("text", "")
            
            input_tokens = response_body.get("prompt_token_count", 0)
            output_tokens = response_body.get("completion_token_count", 0)
            
            result = {
                "message": text_content,
                "stop_reason": response_body.get("stop_reason", "stop"),
            }
            
        else:
            # Default parsing (try common fields)
            text_content = response_body.get("completion", response_body.get("text", ""))
            input_tokens = response_body.get("input_tokens", 0)
            output_tokens = response_body.get("output_tokens", 0)
            
            result = {
                "message": text_content,
                "stop_reason": "stop",
            }
        
        # Calculate cost
        cost = self._calculate_cost(input_tokens, output_tokens)
        
        # Update stats
        self._update_stats(input_tokens, output_tokens, cost)
        
        # Add internal fields for logging (will be removed before returning)
        result['input_tokens'] = input_tokens
        result['output_tokens'] = output_tokens
        result['cost'] = cost
        
        return result
    
    def _estimate_input_tokens(self, messages: List[Dict], system_prompt: Optional[str] = None) -> int:
        """Estimate input tokens for a message"""
        # Simple estimation: count all text content
        # More accurate would be to use a tokenizer, but this gives a rough estimate
        total_chars = 0
        
        if system_prompt:
            total_chars += len(system_prompt)
        
        for message in messages:
            if isinstance(message.get("content"), str):
                total_chars += len(message["content"])
            elif isinstance(message.get("content"), list):
                for item in message["content"]:
                    if isinstance(item, dict):
                        if item.get("type") == "text":
                            total_chars += len(item.get("text", ""))
                        elif item.get("type") == "tool_result":
                            total_chars += len(str(item.get("content", "")))
                        elif item.get("type") == "tool_use":
                            total_chars += len(str(item.get("input", {})))
        
        # Rough estimate: 1 token per 4 characters for Claude models
        # This is conservative to avoid underestimating
        return total_chars // 3
    
    def _calculate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Calculate cost based on token usage"""
        pricing = BEDROCK_PRICING.get(self.model_id, {"input": 0.003, "output": 0.015})
        input_cost = (input_tokens / 1000) * pricing["input"]
        output_cost = (output_tokens / 1000) * pricing["output"]
        return input_cost + output_cost
    
    def _update_stats(self, input_tokens: int, output_tokens: int, cost: float) -> None:
        """Update instance and global statistics"""
        self.stats.tokens_sent += input_tokens
        self.stats.tokens_received += output_tokens
        self.stats.instance_cost += cost
        self.stats.api_calls += 1
        
        # Update global stats
        with GLOBAL_STATS_LOCK:
            GLOBAL_STATS.total_cost += cost
            GLOBAL_STATS.last_query_timestamp = time.time()
            
            # Check cost limits
            if 0 < self.config.per_instance_cost_limit <= self.stats.instance_cost:
                msg = f"Instance cost limit exceeded: {self.stats.instance_cost:.4f} > {self.config.per_instance_cost_limit}"
                raise InstanceCostLimitExceededError(msg)
            
            if 0 < self.config.total_cost_limit <= GLOBAL_STATS.total_cost:
                msg = f"Total cost limit exceeded: {GLOBAL_STATS.total_cost:.4f} > {self.config.total_cost_limit}"
                raise TotalCostLimitExceededError(msg)
    
    def query(self, history: History, action_prompt: str = "> ") -> dict:
        """Query the Bedrock model"""
        messages, system_prompt = self._format_messages_for_bedrock(history)
        
        # Add action prompt as the last user message if needed
        if action_prompt and action_prompt != "> ":
            messages.append({
                "role": "user",
                "content": [{"type": "text", "text": action_prompt}]
            })
        
        # Count tokens BEFORE sending to avoid context window errors
        estimated_tokens = self._estimate_input_tokens(messages, system_prompt)
        self.logger.debug(f"Estimated input tokens: {estimated_tokens}, Max: {self.max_input_tokens}")
        if hasattr(self, 'max_input_tokens') and self.max_input_tokens and estimated_tokens > self.max_input_tokens:
            msg = f"Input tokens {estimated_tokens} exceed max tokens {self.max_input_tokens}"
            self.logger.warning(msg)
            raise ContextWindowExceededError(msg)
        
        # Prepare request body based on model family
        request_body = self._prepare_request_body(messages, system_prompt)
        
        # Retry logic
        retrying = Retrying(
            stop=stop_after_attempt(self.retry_config.retries),
            wait=wait_random_exponential(
                min=self.retry_config.min_wait,
                max=self.retry_config.max_wait,
            ),
            retry=retry_if_not_exception_type((
                ContextWindowExceededError,
                ContentPolicyViolationError,
                InstanceCostLimitExceededError,
                TotalCostLimitExceededError,
            )),
        )
        
        for attempt in retrying:
            with attempt:
                try:
                    self.logger.debug(f"Invoking Bedrock model {self.model_id}")
                    response = self.bedrock_client.invoke_model(
                        modelId=self.model_id,
                        body=json.dumps(request_body)
                    )
                    
                    # Parse response
                    response_body = json.loads(response["body"].read())
                    
                    # Parse response based on model family
                    result = self._parse_response(response_body)
                    
                    self.logger.debug(f"Received response with {result.get('output_tokens', 0)} tokens (cost: ${result.get('cost', 0):.4f})")
                    
                    # Remove internal fields before returning
                    result.pop('input_tokens', None)
                    result.pop('output_tokens', None)
                    result.pop('cost', None)
                    
                    return result
                    
                except ClientError as e:
                    error_code = e.response["Error"]["Code"]
                    error_message = e.response["Error"]["Message"]
                    
                    if error_code == "ValidationException" and ("max_tokens" in error_message.lower() or "maximum" in error_message.lower() or "context" in error_message.lower()):
                        self.logger.warning(f"Context window exceeded (AWS side): {error_message}")
                        raise ContextWindowExceededError(error_message)
                    elif error_code == "ValidationException" and "content filtering" in error_message.lower():
                        raise ContentPolicyViolationError(error_message)
                    elif error_code == "AccessDeniedException":
                        self.logger.error(f"Access denied to model {self.model_id}: {error_message}")
                        raise
                    elif error_code == "ThrottlingException":
                        self.logger.warning(f"Throttled by AWS Bedrock, retrying... (attempt {attempt.retry_state.attempt_number})")
                        raise
                    else:
                        self.logger.error(f"Bedrock API error: {error_code} - {error_message}")
                        raise
                        
                except BotoCoreError as e:
                    self.logger.error(f"AWS connection error: {e}")
                    raise
                except Exception as e:
                    self.logger.error(f"Unexpected error: {e}")
                    raise
    
    @property
    def instance_cost_limit(self) -> float:
        """Cost limit for the model"""
        return self.config.per_instance_cost_limit