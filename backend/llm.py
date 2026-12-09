import json
import os
import time
import urllib.error
import urllib.request

TIMEOUT = int(os.environ.get("AI_TIMEOUT", "30"))
MAX_STEPS = 5


class Unavailable(Exception):
    pass


def provider():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    return None


def post_json(url, headers, payload):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"content-type": "application/json", **headers})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            reason = f"HTTP {error.code}: {error.read()[:300]!r}"
            retry = error.code == 429 or error.code >= 500
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            reason, retry = repr(error), True
        print(f"LLM request failed (attempt {attempt}): {reason}", flush=True)
        if not retry or attempt == 2:
            raise Unavailable(reason)
        time.sleep(1.5)


def anthropic_call(system, messages, tools):
    payload = {"model": os.environ.get("AI_MODEL", "claude-sonnet-5-5"), "max_tokens": 1500,
               "system": system, "messages": messages}
    if tools:
        payload["tools"] = [{"name": tool["name"], "description": tool["description"],
                             "input_schema": tool.get("parameters") or {"type": "object", "properties": {}}}
                            for tool in tools]
    return post_json("https://api.anthropic.com/v1/messages",
                     {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"}, payload)


def gemini_schema(schema):
    result = {key: value for key, value in schema.items() if key not in ("type", "properties", "items")}
    result["type"] = schema["type"].upper()
    if "properties" in schema:
        result["properties"] = {name: gemini_schema(value) for name, value in schema["properties"].items()}
    if "items" in schema:
        result["items"] = gemini_schema(schema["items"])
    return result


def gemini_call(system, contents, tools):
    payload = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}
    if tools:
        declarations = []
        for tool in tools:
            declaration = {"name": tool["name"], "description": tool["description"]}
            if tool.get("parameters", {}).get("properties"):
                declaration["parameters"] = gemini_schema(tool["parameters"])
            declarations.append(declaration)
        payload["tools"] = [{"functionDeclarations": declarations}]
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    return post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                     {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, payload)


def openrouter_call(messages, tools):
    payload = {"model": os.environ.get("OPENROUTER_MODEL", "anthropic/claude-haiku-5.5"), "messages": messages,
               "max_tokens": 1500}
    if tools:
        payload["tools"] = [{"type": "function", "function": {
            "name": tool["name"], "description": tool["description"],
            "parameters": tool.get("parameters") or {"type": "object", "properties": {}}}} for tool in tools]
    data = post_json("https://openrouter.ai/api/v1/chat/completions",
                     {"authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"], "x-title": "VNS"}, payload)
    if "error" in data:
        print("LLM error:", data["error"], flush=True)
        raise Unavailable(str(data["error"]))
    return data["choices"][0]["message"]


def complete(system, prompt):
    text, _ = run(system, prompt)
    return text


def run(system, prompt, tools=(), execute=None):
    name = provider()
    if not name:
        return None, []
    calls = []
    started = time.time()

    def check_time():
        if time.time() - started > 120:
            raise Unavailable("agent took longer than 120 s")
    try:
        if name == "anthropic":
            messages = [{"role": "user", "content": prompt}]
            for _ in range(MAX_STEPS):
                check_time()
                data = anthropic_call(system, messages, tools)
                blocks = data["content"]
                uses = [block for block in blocks if block["type"] == "tool_use"]
                if not uses:
                    return "".join(block.get("text", "") for block in blocks).strip(), calls
                messages.append({"role": "assistant", "content": blocks})
                results = []
                for use in uses:
                    calls.append(use["name"])
                    results.append({"type": "tool_result", "tool_use_id": use["id"],
                                    "content": json.dumps(execute(use["name"], use["input"] or {}), ensure_ascii=False, default=str)})
                messages.append({"role": "user", "content": results})
        elif name == "openrouter":
            messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
            for _ in range(MAX_STEPS):
                check_time()
                message = openrouter_call(messages, tools)
                uses = message.get("tool_calls") or []
                if not uses:
                    return (message.get("content") or "").strip(), calls
                messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": uses})
                for use in uses:
                    calls.append(use["function"]["name"])
                    args = json.loads(use["function"].get("arguments") or "{}")
                    messages.append({"role": "tool", "tool_call_id": use["id"],
                                     "content": json.dumps(execute(use["function"]["name"], args), ensure_ascii=False, default=str)})
        else:
            contents = [{"role": "user", "parts": [{"text": prompt}]}]
            for _ in range(MAX_STEPS):
                check_time()
                data = gemini_call(system, contents, tools)
                content = data["candidates"][0].get("content") or {"role": "model", "parts": []}
                parts = content.get("parts", [])
                uses = [part["functionCall"] for part in parts if "functionCall" in part]
                if not uses:
                    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip(), calls
                contents.append(content)
                responses = []
                for use in uses:
                    calls.append(use["name"])
                    result = json.loads(json.dumps(execute(use["name"], use.get("args") or {}), ensure_ascii=False, default=str))
                    responses.append({"functionResponse": {"name": use["name"], "response": {"result": result}}})
                contents.append({"role": "user", "parts": responses})
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise Unavailable(f"bad model reply: {error}") from error
    raise Unavailable("too many tool steps")
