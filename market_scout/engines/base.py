import json, re

class EngineError(Exception): pass

def extract_json(text):
    """Pull the first JSON object out of a model reply (handles ``` fences and chatter)."""
    if isinstance(text, dict): return text
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try: return json.loads(t)
    except Exception: pass
    a = t.find("{")
    if a == -1: raise EngineError("model did not return JSON")
    try: obj, _ = json.JSONDecoder().raw_decode(t[a:])      # first object only; ignore trailing text
    except Exception as e: raise EngineError(f"invalid JSON from model: {e}")
    return obj

def schema_note(schema):
    return "\n\nReturn ONLY one JSON object, no prose, no code fences." + (f" It must match this JSON schema:\n{json.dumps(schema)}" if schema else "")

class Engine:
    name = "base"; model = ""
    async def generate_json(self, *, system, user, schema=None, task="", history=None):
        """Returns (obj, usage). usage = {input_tokens, output_tokens, cost_usd?}."""
        raise NotImplementedError
    async def generate_text(self, *, system, user, task=""):
        raise NotImplementedError
