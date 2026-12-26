import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from ..config import settings
from .security import sanitize_messages

class ProviderError(RuntimeError): pass
class ProviderConfigurationError(ProviderError): pass

@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict

@dataclass
class Completion:
    content: str | None
    tool_calls: list[ToolCall]

class ChatProvider(Protocol):
    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Completion: ...

class OpenAICompatibleProvider:
    def __init__(self, endpoint: str, model: str, api_key: str, timeout: float):
        self.endpoint=endpoint.rstrip("/")
        if not self.endpoint.endswith("/chat/completions"): self.endpoint += "/chat/completions"
        self.model=model; self.api_key=api_key; self.timeout=timeout

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Completion:
        safe_messages,_=sanitize_messages(messages)
        body={"model":self.model,"messages":safe_messages,"temperature":0.1}
        if tools: body["tools"]=tools; body["tool_choice"]="auto"
        req=urllib.request.Request(self.endpoint,data=json.dumps(body).encode(),headers={"Authorization":f"Bearer {self.api_key}","Content-Type":"application/json"},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=self.timeout) as response: data=json.loads(response.read(2_000_000))
        except TimeoutError as exc: raise ProviderError("AI provider timed out") from exc
        except urllib.error.HTTPError as exc:
            if exc.code in {401,403}: raise ProviderError("AI provider rejected the configured credentials") from exc
            if exc.code==429: raise ProviderError("AI provider rate limited this request") from exc
            raise ProviderError(f"AI provider returned HTTP status {exc.code}") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason,TimeoutError): raise ProviderError("AI provider timed out") from exc
            raise ProviderError("AI provider request failed") from exc
        except (OSError,ValueError) as exc: raise ProviderError("AI provider returned an invalid response") from exc
        try:
            message=data["choices"][0]["message"]
            calls=[]
            for item in message.get("tool_calls",[]):
                arguments=json.loads(item["function"].get("arguments") or "{}")
                if not isinstance(arguments,dict):raise ProviderError("AI provider returned invalid tool arguments")
                calls.append(ToolCall(id=str(item["id"]),name=str(item["function"]["name"]),arguments=arguments))
            return Completion(message.get("content"),calls)
        except (KeyError,IndexError,TypeError,ValueError) as exc: raise ProviderError("AI provider returned an invalid response") from exc

class FakeProvider:
    """Deterministic provider for local tests. It can return scripted completions."""
    def __init__(self, completions: list[Completion] | None = None): self.completions=list(completions or []); self.calls=[]
    def complete(self,messages:list[dict],tools:list[dict]|None=None)->Completion:
        self.calls.append((messages,tools))
        if self.completions: return self.completions.pop(0)
        refs=[]
        for msg in reversed(messages):
            if msg.get("role")=="tool":
                try:
                    result=json.loads(msg["content"])
                    refs.extend(result.get("citations",[]))
                except Exception: pass
        unique=[]
        for r in refs:
            if r not in unique: unique.append(r)
        return Completion(json.dumps({"answer":"This explanation is based on retrieved repository evidence.","citations":unique[:3]}),[])

def configured_provider() -> ChatProvider:
    if not (settings.ai_endpoint and settings.ai_model and settings.ai_api_key):
        raise ProviderConfigurationError("AI is not configured. Set REPOGYM_AI_ENDPOINT, REPOGYM_AI_MODEL, and REPOGYM_AI_API_KEY.")
    return OpenAICompatibleProvider(settings.ai_endpoint,settings.ai_model,settings.ai_api_key,settings.ai_timeout_seconds)
