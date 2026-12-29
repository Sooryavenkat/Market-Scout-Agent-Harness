import os, httpx
from .base import Engine, EngineError, extract_json, schema_note

class GeminiEngine(Engine):
    name = "gemini"
    def __init__(self, model=None, client=None, timeout_s=120):
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"); self.client = client; self.timeout_s = timeout_s
    async def _post(self, system, user):
        key = os.environ.get("GEMINI_API_KEY")
        if not key: raise EngineError("GEMINI_API_KEY is not set")
        c = self.client or httpx.AsyncClient(timeout=self.timeout_s)
        r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", headers={"x-goog-api-key": key},
                         json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}]})
        if r.status_code != 200: raise EngineError(f"gemini HTTP {r.status_code}")
        j = r.json(); u = j.get("usageMetadata", {})
        text = "".join(p.get("text", "") for c_ in j.get("candidates", [])[:1] for p in c_.get("content", {}).get("parts", []))
        return text, {"input_tokens": u.get("promptTokenCount", 0), "output_tokens": u.get("candidatesTokenCount", 0)}
    async def generate_json(self, *, system, user, schema=None, task="", history=None):
        t, u = await self._post(system, user + ("\n\n" + "\n\n".join(history) if history else "") + schema_note(schema)); return extract_json(t), u
    async def generate_text(self, *, system, user, task=""): return await self._post(system, user)
