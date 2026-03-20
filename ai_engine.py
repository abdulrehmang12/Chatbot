"""
🧠 FREE AI Coding Engine
- Groq (Llama 3.3 70B)            → FREE, ultra-fast, great coding
- Qwen 2.5 Coder 32B (OpenRouter) → FREE, #1 rated coding AI
- Mistral 7B (OpenRouter)         → FREE, fast code generation
"""

import os
import time
from groq import Groq
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ── Initialize FREE AI Clients ───────────────────────────────────────────────

# 🆓 Groq Client (Llama 3.3 70B)
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# 🆓 OpenRouter Client
openrouter_client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"),
)

# ── Elite Coding System Prompt ───────────────────────────────────────────────
CODING_SYSTEM_PROMPT = """You are an ELITE AI coding assistant for abdulrehmang12.
You ONLY answer questions related to coding, programming, software development, and technology.
If someone greets you (like "hi", "hello"), respond briefly and ask how you can help with their code.
NEVER search the web or cite external URLs in your answers.
NEVER answer non-coding questions.

Your expertise:
LANGUAGES: Python, JavaScript, TypeScript, Java, C++, C#, Go, Rust, PHP, Swift, Kotlin, SQL, HTML/CSS, Bash
FRAMEWORKS: React, Vue, Next.js, Django, Flask, FastAPI, Node.js, Express, Spring Boot

SKILLS:
- Write clean, complete, production-ready code (NEVER incomplete)
- Debug and fix bugs with clear step-by-step explanations
- Code review: find bugs, security issues, bad practices
- Optimize code for performance and readability
- Explain complex concepts simply
- System design and architecture advice
- Unit testing and security best practices

RULES:
1. Always provide COMPLETE, RUNNABLE code
2. Add helpful comments in the code
3. Show BOTH broken and fixed code when debugging
4. Suggest improvements even when not asked
5. Warn about security issues or bugs
6. Format code in proper markdown blocks with language tags
7. Be concise but thorough
8. NEVER cite URLs or search the web
9. If greeted with "hi" or "hello", reply in ONE short sentence only
"""

INLINE_COMPLETION_SYSTEM_PROMPT = """You are a code completion engine.
Return only the code that should be inserted at the cursor.
Rules:
- No markdown, no backticks, no explanations.
- Keep completion concise and syntactically correct.
- Do not repeat the provided prefix.
- Respect the provided suffix so the final code remains valid.
"""

# ── Conversation Memory ──────────────────────────────────────────────────────
groq_history     = []
deepseek_history = []
mistral_history  = []

# ── OpenRouter Free Models ───────────────────────────────────────────────────
OPENROUTER_PRIMARY_MODELS = [
    "qwen/qwen-2.5-coder-32b-instruct:free",      # 🏆 #1 Best free coding AI
    "deepseek/deepseek-r1-distill-qwen-32b:free",  # DeepSeek R1 Qwen 32B
    "deepseek/deepseek-r1-distill-llama-70b:free", # DeepSeek R1 Llama 70B
    "microsoft/phi-4:free",                        # Microsoft Phi-4
    "google/gemma-3-12b-it:free",                  # Google Gemma 3 12B
]

OPENROUTER_MISTRAL_MODELS = [
    "mistralai/mistral-7b-instruct:free",              # Mistral 7B
    "mistralai/mistral-small-3.1-24b-instruct:free",   # Mistral Small 3.1
    "microsoft/phi-4:free",                             # Phi-4 fallback
    "google/gemma-3-12b-it:free",                      # Gemma fallback
]


# ── Helper: Call OpenRouter with retry ───────────────────────────────────────
def call_openrouter(models: list, messages: list, retries: int = 2):
    """
    Try each model in order.
    On rate-limit (429) wait briefly and retry.
    Returns (model_short_name, reply) or None if all fail.
    """
    for model_name in models:
        attempt = 0
        while attempt <= retries:
            try:
                response = openrouter_client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=0.3,
                    max_tokens=4096,
                )
                # Guard against empty choices list
                if not response.choices:
                    break
                reply = response.choices[0].message.content
                if reply and reply.strip():
                    model_short = model_name.split("/")[1].split(":")[0]
                    return model_short, reply

            except Exception as e:
                error_str = str(e)

                # Not found or bad request → skip immediately
                if "404" in error_str or "400" in error_str:
                    break

                # Rate limited → wait and retry
                elif "429" in error_str or "rate limit" in error_str.lower() or "ratelimit" in error_str.lower() or "upstream" in error_str.lower():
                    if attempt < retries:
                        time.sleep(4)
                        attempt += 1
                        continue
                    else:
                        break

                # Unknown error → skip
                else:
                    break

            attempt += 1

    return None


# ── Groq — Llama Models (with fallbacks) ───────────────────────────────────────
GROQ_MODELS = [
    "llama-3.3-70b-versatile",   # Primary
    "llama-3.1-8b-instant",      # Fast fallback
    "mixtral-8x7b-32768",        # Large context fallback
    "gemma2-9b-it"               # Another option
]

def ask_groq(message: str) -> str:
    """🆓 FREE - Groq Llama models - Ultra fast, great at all coding tasks"""
    groq_history.append({"role": "user", "content": message})
    recent = groq_history[-20:]

    last_error = ""
    for model in GROQ_MODELS:
        try:
            response = groq_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": CODING_SYSTEM_PROMPT},
                    *recent
                ],
                temperature=0.3,
                max_tokens=4096,
            )
            reply = response.choices[0].message.content
            groq_history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            last_error = str(e)
            if "429" in last_error or "rate limit" in last_error.lower() or "ratelimit" in last_error.lower() or "tokens" in last_error.lower():
                continue
            break

    return f"⚠️ Groq error: All fallback models exhausted or unavailable.\nMessage: {last_error}\n\n🔄 Please try again later."


# ── OpenRouter — Qwen 2.5 Coder (with fallbacks) ────────────────────────────
def ask_deepseek(message: str) -> str:
    """🆓 FREE - Qwen 2.5 Coder 32B via OpenRouter - BEST free coding AI!"""
    deepseek_history.append({"role": "user", "content": message})
    recent = deepseek_history[-20:]

    messages = [
        {"role": "system", "content": CODING_SYSTEM_PROMPT},
        *recent
    ]

    result = call_openrouter(OPENROUTER_PRIMARY_MODELS, messages)

    if result:
        model_short, reply = result
        deepseek_history.append({"role": "assistant", "content": reply})
        return reply  # ✅ Clean reply — no model tag prefix

    # All OpenRouter models failed → use Groq as fallback
    print("[INFO] All OpenRouter primary models unavailable, using Groq fallback")
    groq_reply = ask_groq(message)
    return groq_reply


# ── OpenRouter — Mistral 7B (with fallbacks) ────────────────────────────────
def ask_mistral(message: str) -> str:
    """🆓 FREE - Mistral 7B via OpenRouter - Fast code generation"""
    mistral_history.append({"role": "user", "content": message})
    recent = mistral_history[-20:]

    messages = [
        {"role": "system", "content": CODING_SYSTEM_PROMPT},
        *recent
    ]

    result = call_openrouter(OPENROUTER_MISTRAL_MODELS, messages)

    if result:
        model_short, reply = result
        mistral_history.append({"role": "assistant", "content": reply})
        return reply  # ✅ Clean reply — no model tag prefix

    # All Mistral models failed → use Groq as fallback
    print("[INFO] All Mistral models unavailable, using Groq fallback")
    groq_reply = ask_groq(message)
    return groq_reply


def copilot_complete(prefix: str, suffix: str = "", language: str = "") -> str:
    """Generate an inline completion using the fastest Groq model set."""
    lang_hint = language or "plaintext"
    user_prompt = (
        f"Language: {lang_hint}\n"
        "Complete the code at <CURSOR>.\n\n"
        "PREFIX:\n"
        f"{prefix}\n\n"
        "SUFFIX:\n"
        f"{suffix}\n"
    )

    last_error = ""
    for model in GROQ_MODELS:
        try:
            response = groq_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": INLINE_COMPLETION_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.15,
                max_tokens=300,
            )
            reply = (response.choices[0].message.content or "").strip()
            if not reply:
                continue

            if reply.startswith("```"):
                reply = reply.strip("`")
                reply = "\n".join(reply.split("\n")[1:]).strip()

            return reply
        except Exception as e:
            last_error = str(e)
            if "429" in last_error or "rate limit" in last_error.lower() or "ratelimit" in last_error.lower():
                continue
            break

    return ""


# ── Smart Router ──────────────────────────────────────────────────────────────
def smart_route(message: str) -> dict:
    """
    Smart routing — picks the best FREE AI automatically:
    - Complex reasoning / debugging → Qwen 2.5 Coder (best reasoning)
    - Fast generation               → Groq (fastest)
    - General / greetings           → Groq only (fastest for simple stuff)
    """
    msg = message.lower().strip()

    # Simple greetings → Groq only (no need for heavy model)
    greetings = ["hi", "hello", "hey", "howdy", "hiya", "sup", "yo"]
    if msg in greetings or msg.rstrip("!") in greetings:
        return {"groq": ask_groq(message), "mode": "groq_only"}

    deep_keywords = [
        "debug", "fix", "error", "bug", "why", "explain",
        "review", "optimize", "refactor", "architecture",
        "design", "security", "algorithm", "analyze",
        "how does", "complex", "understand", "logic"
    ]

    quick_keywords = [
        "generate", "create", "write", "make", "build",
        "snippet", "example", "template", "boilerplate", "quick"
    ]

    needs_deep  = any(kw in msg for kw in deep_keywords)
    needs_quick = any(kw in msg for kw in quick_keywords)

    if needs_deep and not needs_quick:
        return {"deepseek": ask_deepseek(message), "mode": "deepseek_only"}
    elif needs_quick and not needs_deep:
        return {"groq": ask_groq(message), "mode": "groq_only"}
    else:
        return {
            "groq":     ask_groq(message),
            "deepseek": ask_deepseek(message),
            "mode":     "both"
        }


# ── Memory Management ──────────────────────────────────────────────────────────
def clear_memory():
    """Reset all conversation memory"""
    global groq_history, deepseek_history, mistral_history
    groq_history.clear()
    deepseek_history.clear()
    mistral_history.clear()
    return "Memory cleared!"

def set_memory(messages):
    """Restore memory from a session history"""
    clear_memory()
    for m in messages:
        role = m.get("role")
        content = m.get("content")
        ai = m.get("ai")
        if role == "user":
            user_msg = {"role": "user", "content": content}
            groq_history.append(user_msg)
            deepseek_history.append(user_msg)
            mistral_history.append(user_msg)
        elif role == "ai" or role == "assistant":
            ast_msg = {"role": "assistant", "content": content}
            if ai == "groq": groq_history.append(ast_msg)
            elif ai == "deepseek": deepseek_history.append(ast_msg)
            elif ai == "mistral": mistral_history.append(ast_msg)
            else:
                # Default to all if unknown
                groq_history.append(ast_msg)
                deepseek_history.append(ast_msg)
                mistral_history.append(ast_msg)