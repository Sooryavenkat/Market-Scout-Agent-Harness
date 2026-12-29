import os
from .base import Engine, EngineError
from .mock import MockEngine
from .claude_code import ClaudeCodeEngine
from .anthropic import AnthropicEngine
from .gemini import GeminiEngine

def get_engine(name=None):
    name = (name or os.environ.get("ENGINE", "mock")).lower()
    return {"mock": MockEngine, "claude_code": ClaudeCodeEngine, "anthropic": AnthropicEngine, "gemini": GeminiEngine}[name]()
