import os, httpx
from .base import Engine, EngineError, extract_json, schema_note

class AnthropicEngine(Engine):
    name = "anthropic"
    def __init__(self, model=None, client=None, timeout_s=120):
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-6"); self.client = client; self.timeout_s = timeout_s
    async def _post(self, system, user):
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key: raise EngineError("ANTHROPIC_API_KEY is not set")
        c = self.client or httpx.AsyncClient(timeout=self.timeout_s)
        r = await c.post("https://api.anthropic.com/v1/messages", headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                         json={"model": self.model, "max_tokens": 2000, "system": system, "messages": [{"role": "user", "content": user}]})
        if r.status_code != 200: raise EngineError(f"anthropic HTTP {r.status_code}")
        j = r.json(); u = j.get("usage", {})
        return "".join(b.get("text", "") for b in j.get("content", [])), {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0)}
    async def generate_json(self, *, system, user, schema=None, task="", history=None):
        t, u = await self._post(system, user + ("\n\n" + "\n\n".join(history) if history else "") + schema_note(schema)); return extract_json(t), u
    async def generate_text(self, *, system, user, task=""): return await self._post(system, user)
