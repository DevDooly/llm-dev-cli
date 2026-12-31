"""Small, explicit HTTP adapters. Secrets never enter project files or provider URLs."""

from __future__ import annotations

import getpass
import http.client
import ipaddress
import os
import re
import ssl
import sys
import warnings
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

from .files import ProjectError, as_json, decode, parse_object
from .inspection import redact
from .metering import Usage

PROVIDERS = ("ollama", "openai", "anthropic", "gemini", "compatible")
DEFAULTS = {
    "openai": ("https://api.openai.com/v1", "gpt-5.4-mini", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "claude-haiku-4-5", "ANTHROPIC_API_KEY"),
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta",
        "gemini-3.1-flash-lite",
        "GEMINI_API_KEY",
    ),
    "ollama": ("http://127.0.0.1:11434", "", ""),
    "compatible": ("", "", "LLM_DEV_API_KEY"),
}
CLOUD = ("openai", "anthropic", "gemini")
MAX_RESPONSE = 1024 * 1024
MAX_KEY = 1024
MODEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:/@+-]{0,159}")
PRIVATE = re.compile(
    r"(?i)(?:[\w.+-]{1,64}@[\w.-]+\.[a-z]{2,}|01[016789][- ]?\d{3,4}[- ]?\d{4}|"
    r"\d{6}-?[1-8]\d{6}|\bbearer\s+[^\s,;]+)"
)
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def sanitize(value: str, secret: str = "", *, multiline: bool = False) -> str:
    if secret:
        value = value.replace(secret, "[redacted]")
    clean = PRIVATE.sub("[redacted]", redact(value))
    if multiline:
        return "\n".join(
            CONTROL.sub(" ", line.expandtabs(4)) for line in clean.splitlines()
        ).strip()
    return CONTROL.sub(" ", clean).strip()


def valid_model(name: object) -> bool:
    return bool(
        isinstance(name, str)
        and MODEL.fullmatch(name)
        and ".." not in name
        and "//" not in name
        and sanitize(name) == name
    )


def _key(provider: str, *, ask: bool, stdin: bool) -> str:
    name = DEFAULTS[provider][2]
    if provider == "ollama":
        if ask or stdin:
            raise ProjectError(
                "로컬 Ollama에는 키를 보내지 않습니다. 인증 프록시는 compatible을 사용하세요."
            )
        return ""
    value = os.getenv(name, "")
    if stdin:
        if sys.stdin.isatty():
            raise ProjectError("키를 직접 입력할 때는 --ask-key를 사용하세요.")
        value = sys.stdin.readline(MAX_KEY + 3).rstrip("\r\n")
    elif ask or (not value and provider in CLOUD):
        if not sys.stdin.isatty():
            raise ProjectError(f"{name} 환경변수 또는 --key-stdin으로 키를 제공하세요.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                value = getpass.getpass(f"  {provider} API 키 (표시·저장하지 않음) > ")
            except (getpass.GetPassWarning, EOFError, OSError):
                raise ProjectError(
                    "키를 숨겨 입력할 수 없습니다. 환경변수 또는 --key-stdin을 사용하세요."
                ) from None
    if not value and provider == "compatible" and not (ask or stdin):
        return ""
    return validate_key(value)


def validate_key(value: str) -> str:
    if not re.fullmatch(r"[!-~]{1,1024}", value):
        raise ProjectError("키가 비었거나 공백, 제어 문자 또는 허용 길이를 확인해야 합니다.")
    return value


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    prefix: str
    local: bool

    @classmethod
    def parse(cls, base: str, provider: str) -> Target:
        if not base or not base.isascii() or re.search(r"[\s\\?#\x00-\x1f\x7f]", base):
            raise ProjectError("API 기본 주소를 확인하세요. 예) https://llm.example.com/v1")
        try:
            url = urlsplit(base)
            port = url.port
            host = url.hostname or ""
        except ValueError:
            raise ProjectError("API 주소 또는 포트가 잘못되었습니다.") from None
        if (
            url.scheme not in ("http", "https")
            or not host
            or url.username is not None
            or url.password is not None
            or port == 0
            or url.netloc.endswith(":")
            or not re.fullmatch(r"[a-zA-Z0-9.:-]+", host)
            or not re.fullmatch(r"(/[a-zA-Z0-9_.~-]+)*/?", url.path)
            or any(part in (".", "..") for part in url.path.split("/"))
        ):
            raise ProjectError("기본 주소에 경로 외의 인증 정보, 쿼리 또는 잘못된 문자가 있습니다.")
        if host == "localhost":
            host = "127.0.0.1"
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if provider == "ollama" and not local:
            raise ProjectError(
                "ollama는 이 컴퓨터의 루프백 주소만 사용합니다. 사내 게이트웨이는 compatible을 선택하세요."
            )
        if not local and url.scheme != "https":
            raise ProjectError(
                "원격 모델에는 HTTPS를 사용하세요. HTTP는 로컬 루프백에서만 허용됩니다."
            )
        return cls(
            url.scheme,
            host,
            port or (443 if url.scheme == "https" else 80),
            url.path.rstrip("/"),
            local,
        )


def _response_error(status: int) -> ProjectError:
    if 300 <= status < 400:
        hint = "리디렉션을 따르지 않았습니다. 최종 API 주소를 확인하세요."
    elif status in (401, 403):
        hint = "키, 조직과 모델 사용 권한을 확인하세요."
    elif status == 404:
        hint = "모델 ID와 API 기본 주소를 확인하세요."
    elif status == 429:
        hint = "요청 빈도, 잔여 할당량과 결제 설정을 확인하세요."
    elif status in (400, 422):
        hint = "키, 입력 크기와 모델의 요청 형식 지원 여부를 확인하세요."
    elif status >= 500:
        hint = "모델 서버 상태를 확인하고 잠시 후 다시 실행하세요."
    else:
        hint = "모델 서버와 요청 설정을 확인하세요."
    return ProjectError(f"모델 API 오류 (HTTP {status}). {hint}")


@dataclass
class Client:
    provider: str
    model: str
    target: Target
    timeout: float
    secret: str = field(default="", repr=False)
    ca_file: str | None = field(default=None, repr=False)
    auth: str = "bearer"
    last_usage: Usage = field(default_factory=Usage, init=False, repr=False, compare=False)

    @classmethod
    def connect(
        cls,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        *,
        timeout: float = 60,
        ask: bool = False,
        stdin: bool = False,
        ca_file: str | None = None,
        auth: str = "bearer",
    ) -> Client:
        provider = provider or os.getenv("LLM_DEV_PROVIDER") or "ollama"
        if provider == "claude":
            provider = "anthropic"
        if provider == "compatible":
            base_url = base_url or os.getenv("LLM_DEV_BASE_URL")
        model = model or os.getenv("LLM_DEV_MODEL")
        if not model and provider == "ollama":
            model = os.getenv("OLLAMA_MODEL")
        client = cls.configured(provider, model, base_url, timeout, auth, ca_file=ca_file)
        client.authorize(_key(provider, ask=ask, stdin=stdin))
        return client

    @classmethod
    def configured(
        cls,
        provider: str,
        model: str | None,
        base_url: str | None,
        timeout: float,
        auth: str,
        *,
        ca_file: str | None = None,
        listing: bool = False,
    ) -> Client:
        """Resolve only explicit settings. Web requests must never inherit CLI credentials."""
        if provider not in PROVIDERS:
            raise ProjectError(
                f"모델 제공자를 확인하세요. 사용 가능 값은 {', '.join(PROVIDERS)}입니다."
            )
        if not 0 < timeout <= 300:
            raise ProjectError("--ai-timeout은 0초 초과 300초 이하여야 합니다.")
        if provider in CLOUD and base_url is not None:
            raise ProjectError(
                "공식 API 주소는 바꿀 수 없습니다. 사내 모델에는 compatible을 사용하세요."
            )
        if auth not in ("bearer", "x-api-key", "api-key") or (
            provider != "compatible" and (auth != "bearer" or ca_file)
        ):
            raise ProjectError("인증 헤더와 추가 CA는 compatible에서만 지정할 수 있습니다.")
        base, default, _ = DEFAULTS[provider]
        if provider == "compatible":
            base = base_url or ""
            if not base:
                raise ProjectError(
                    "사내 서버의 --base-url을 지정하세요. 예) https://llm.example.com/v1"
                )
        elif provider == "ollama":
            base = base_url or base
        target = Target.parse(base, provider)
        if ca_file and target.scheme != "https":
            raise ProjectError("--ca-file에는 HTTPS 주소가 필요합니다.")
        model = model or default
        if not listing and not valid_model(model) and (model or provider != "ollama"):
            raise ProjectError("--model에 사용할 모델 ID를 입력하세요.")
        return cls(provider, model, target, timeout, ca_file=ca_file, auth=auth)

    def authorize(self, secret: str, *, listing: bool = False) -> None:
        if self.provider == "ollama" and secret:
            raise ProjectError("로컬 Ollama에는 키를 보내지 않습니다.")
        if not secret and self.provider in CLOUD:
            raise ProjectError("선택한 제공자의 API 키를 입력하세요.")
        if secret and secret in self.model:
            raise ProjectError("키를 모델명으로 사용할 수 없습니다.")
        self.secret = validate_key(secret) if secret else ""
        if self.provider == "ollama" and not listing:
            self._select_local()

    def _local_names(self, path: str) -> list[str]:
        models = self._request(path).get("models")
        if not isinstance(models, list):
            raise ProjectError("Ollama 모델 목록을 읽을 수 없습니다.")
        return [
            m["name"]
            for m in models
            if isinstance(m, dict)
            and valid_model(m.get("name"))
            and not (m.get("remote_host") or m.get("remote_model"))
            and not re.search(r"[:_-]cloud(?:$|[-:])", m["name"], re.I)
        ]

    def models(self) -> list[str]:
        """Read one bounded page. Keep only valid IDs, never any server-supplied labels."""
        if self.provider == "ollama":
            names = self._local_names("/api/tags")
        else:
            gemini = self.provider == "gemini"
            path = {"gemini": "/models?pageSize=1000", "anthropic": "/models?limit=1000"}
            response = self._request(path.get(self.provider, "/models"))
            entries = response.get("models" if gemini else "data")
            if not isinstance(entries, list):
                raise ProjectError("모델 목록을 읽지 못했습니다. 모델 ID를 직접 입력하세요.")
            names = []
            for item in entries:
                if not isinstance(item, dict):
                    continue
                name = item.get("name" if gemini else "id")
                if not isinstance(name, str):
                    continue
                if gemini:
                    methods = item.get("supportedGenerationMethods", ["generateContent"])
                    if not isinstance(methods, list) or "generateContent" not in methods:
                        continue
                    name = name.removeprefix("models/")
                if valid_model(name) and not (self.secret and self.secret in name):
                    names.append(name)
        if not names:
            if self.provider == "ollama":
                raise ProjectError("설치된 로컬 모델이 없습니다. ollama list로 확인하세요.")
            raise ProjectError(
                "선택할 수 있는 모델이 없습니다. 권한을 확인하거나 모델 ID를 입력하세요."
            )
        return list(dict.fromkeys(names))[:1000]

    def _select_local(self) -> None:
        names = self._local_names("/api/tags")
        if not names:
            raise ProjectError("Ollama에 설치된 로컬 모델이 없습니다. ollama list로 확인하세요.")
        if not self.model:
            if len(names) > 1:
                active = [name for name in self._local_names("/api/ps") if name in names]
                if len(active) != 1:
                    raise ProjectError(
                        f"--model로 사용할 로컬 모델을 지정하세요. {', '.join(names[:8])}"
                    )
                self.model = active[0]
            else:
                self.model = names[0]
        if self.model not in names:
            if self.model + ":latest" in names:
                self.model += ":latest"
            else:
                raise ProjectError(
                    "설치된 로컬 모델을 선택하세요. ollama list로 확인할 수 있습니다."
                )
        info = self._request("/api/show", {"model": self.model})
        if info.get("remote_host") or info.get("remote_model"):
            raise ProjectError("Ollama 클라우드 모델에는 연결하지 않습니다.")

    def identity(self) -> dict:
        return {"provider": self.provider, "model": self.model}

    def _request(self, path: str, body: dict | None = None) -> dict:
        target = self.target
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.provider == "anthropic":
            headers.update({"x-api-key": self.secret, "anthropic-version": "2023-06-01"})
        elif self.provider == "gemini":
            headers["x-goog-api-key"] = self.secret
        elif self.secret:
            if self.auth == "bearer":
                headers["Authorization"] = "Bearer " + self.secret
            else:
                headers[self.auth] = self.secret
        conn: http.client.HTTPConnection | None = None
        try:
            if target.scheme == "https":
                context = ssl.create_default_context()
                if self.ca_file:
                    context.load_verify_locations(cafile=self.ca_file)
                conn = http.client.HTTPSConnection(
                    target.host, target.port, context=context, timeout=self.timeout
                )
            else:
                conn = http.client.HTTPConnection(target.host, target.port, timeout=self.timeout)
            payload = as_json(body, compact=True).encode() if body is not None else None
            conn.request(
                "POST" if body is not None else "GET", target.prefix + path, payload, headers
            )
            resp = conn.getresponse()
            if not 200 <= resp.status < 300:
                raise _response_error(resp.status)
            raw = resp.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ProjectError("모델 응답이 1 MiB를 초과했습니다.")
            return parse_object(decode(raw, "모델 응답"), "모델 응답")
        except TimeoutError:
            raise ProjectError(
                "모델 요청이 시간 초과됐습니다. 서버와 --ai-timeout을 확인하세요."
            ) from None
        except ssl.SSLError:
            raise ProjectError("모델 서버의 TLS 인증서와 CA를 확인하세요.") from None
        except (OSError, http.client.HTTPException, ValueError):
            raise ProjectError(
                "모델에 연결할 수 없습니다. 서버 실행 상태, 주소와 CA 설정을 확인하세요."
            ) from None
        finally:
            if conn is not None:
                conn.close()

    def generate(
        self, system: str, user: str, *, limit: int = 1200, structured: bool = False
    ) -> str:
        """Non-streaming answer. Keep usage even for incomplete or malformed responses."""
        self.last_usage = Usage()
        if len(user.encode()) > 32 * 1024:
            raise ProjectError(
                "모델에 보낼 한 사례가 32 KiB를 초과했습니다. 사례의 길이를 줄이세요."
            )
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            if self.provider == "openai":
                result = self._request(
                    "/responses",
                    {
                        "model": self.model,
                        "instructions": system,
                        "input": user,
                        "store": False,
                        "max_output_tokens": limit,
                        **({"text": {"format": {"type": "json_object"}}} if structured else {}),
                    },
                )
                self.last_usage = Usage.read(self.provider, result)
                if result.get("status") == "incomplete":
                    raise ProjectError(
                        "답변이 끝나기 전에 중단됐습니다. 출력 한도와 모델 설정을 확인하세요."
                    )
                if result.get("status") != "completed":
                    raise ValueError
                text = "".join(
                    p["text"]
                    for m in result["output"]
                    if m.get("type") == "message"
                    for p in m["content"]
                    if p.get("type") == "output_text"
                )
            elif self.provider == "anthropic":
                result = self._request(
                    "/messages",
                    {
                        "model": self.model,
                        "system": system,
                        "max_tokens": limit,
                        "messages": messages[1:],
                    },
                )
                self.last_usage = Usage.read(self.provider, result)
                if result.get("stop_reason") == "max_tokens":
                    raise ProjectError(
                        "답변이 출력 한도에 도달했습니다. 한도를 높이거나 질문을 줄이세요."
                    )
                text = "".join(p["text"] for p in result["content"] if p.get("type") == "text")
            elif self.provider == "gemini":
                result = self._request(
                    "/models/" + quote(self.model, safe="") + ":generateContent",
                    {
                        "systemInstruction": {"parts": [{"text": system}]},
                        "contents": [{"role": "user", "parts": [{"text": user}]}],
                        "generationConfig": {
                            **({"responseMimeType": "application/json"} if structured else {}),
                            "maxOutputTokens": limit,
                        },
                    },
                )
                self.last_usage = Usage.read(self.provider, result)
                if result["candidates"][0].get("finishReason") == "MAX_TOKENS":
                    raise ProjectError(
                        "답변이 출력 한도에 도달했습니다. 한도를 높이거나 질문을 줄이세요."
                    )
                text = "".join(
                    p["text"]
                    for p in result["candidates"][0]["content"]["parts"]
                    if not p.get("thought")
                )
            elif self.provider == "ollama":
                result = self._request(
                    "/api/chat",
                    {
                        "model": self.model,
                        "messages": messages,
                        "stream": False,
                        "think": False,
                        **({"format": "json"} if structured else {}),
                        "options": {"temperature": 0, "num_predict": limit},
                    },
                )
                self.last_usage = Usage.read(self.provider, result)
                if result.get("done_reason") == "length":
                    raise ProjectError(
                        "답변이 출력 한도에 도달했습니다. 한도를 높이거나 질문을 줄이세요."
                    )
                if result.get("done") is not True:
                    raise ValueError
                text = result["message"]["content"]
            else:
                result = self._request(
                    "/chat/completions",
                    {
                        "model": self.model,
                        "messages": messages,
                        "max_tokens": limit,
                        "stream": False,
                    },
                )
                self.last_usage = Usage.read(self.provider, result)
                if result["choices"][0].get("finish_reason") == "length":
                    raise ProjectError(
                        "답변이 출력 한도에 도달했습니다. 한도를 높이거나 질문을 줄이세요."
                    )
                text = result["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ValueError
            return text.strip()
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProjectError(
                "모델 응답에서 완성된 텍스트를 읽지 못했습니다. 모델과 API 형식을 확인하세요."
            ) from None

    def complete(self, system: str, data: dict, *, limit: int = 1200) -> dict:
        text = self.generate(system, as_json(data, compact=True), limit=limit, structured=True)
        if text.startswith("```") and text.endswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
        return parse_object(text, "모델 출력")

    def check(self) -> dict:
        answer = self.complete(
            'Return exactly this JSON object: {"ok":true}.', {"task": "connection check"}, limit=512
        )
        if answer.get("ok") is not True:
            raise ProjectError("모델 연결은 됐지만 확인용 JSON 응답이 일치하지 않습니다.")
        return {**self.identity(), "ok": True, "local": self.target.local}
