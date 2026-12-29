"""Drives Claude Code headless with its own tools disabled (local use only)."""
import asyncio, json, os, shutil, tempfile
from .base import Engine, EngineError, extract_json, schema_note

class ClaudeCodeEngine(Engine):
    name = "claude_code"
    def __init__(self, model=None, timeout_s=120):
        self.model = model or os.environ.get("CLAUDE_CODE_MODEL", ""); self.timeout_s = timeout_s
        self.exe = shutil.which("claude")
    async def _run(self, system, prompt):
        if not self.exe: raise EngineError("claude CLI not found on PATH")
        # Minimal context: no MCP servers, no user/project settings or slash commands. Without these, Claude Code loads
        # ~150k tokens of unrelated context per call (measured: $0.035 warm / $0.58 cold vs $0.003 per call).
        cmd = [self.exe, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence", "--system-prompt", system,
               "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "project", "--disable-slash-commands"]
        if self.model: cmd += ["--model", self.model]
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"} if os.environ.get("CLAUDE_CODE_USE_LOGIN", "1") == "1" else None
        p = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env, cwd=tempfile.gettempdir())
        try: out, err = await asyncio.wait_for(p.communicate(prompt.encode("utf-8")), self.timeout_s)
        except asyncio.TimeoutError:
            p.kill(); raise EngineError("claude_code timed out")
        if p.returncode != 0: raise EngineError(f"claude exited {p.returncode}: {err.decode('utf-8','replace')[:200]}")
        try: j = json.loads(out.decode("utf-8", "replace"))
        except Exception: raise EngineError("claude returned non-JSON output")
        if j.get("is_error"): raise EngineError(f"claude error: {str(j.get('result'))[:200]}")
        u = j.get("usage", {}) or {}
        self.model = self.model or next(iter(j.get("modelUsage", {}) or {}), "")
        return j.get("result", ""), {"input_tokens": u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                                      "output_tokens": u.get("output_tokens", 0), "cost_usd": j.get("total_cost_usd", 0)}
    async def generate_json(self, *, system, user, schema=None, task="", history=None):
        prompt = user + ("\n\n" + "\n\n".join(history) if history else "") + schema_note(schema)
        text, usage = await self._run(system, prompt)
        return extract_json(text), usage
    async def generate_text(self, *, system, user, task=""):
        return await self._run(system, user)
