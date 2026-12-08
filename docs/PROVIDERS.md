# AI providers and keys

Snugger can talk to Gemini, OpenAI/ChatGPT, Anthropic/Claude, OpenRouter, xAI,
DeepSeek, Mistral, Groq, a local Ollama server, or any OpenAI-compatible
endpoint. You do not need all of them. One working provider is enough, and
**Auto** moves to another connected provider when one is busy or rejects a
model.

## The important distinction: app subscription vs API key

A **ChatGPT Plus/Pro subscription**, a **Claude app plan** and a **Gemini app
plan** pay for those companies' own chat websites and apps. They do **not**
normally include API access for third-party software such as Snugger.

To use a hosted provider inside Snugger you need an **API key** from that
provider's developer console. API usage is billed separately, per token, to that
developer account. This is why a ChatGPT subscription alone cannot be pasted
into Snugger.

## Gemini (recommended starting point)

1. Open <https://aistudio.google.com/apikey>.
2. Create an API key in a Google AI Studio project.
3. In Snugger, open **Settings → Intelligence**.
4. Choose **Gemini** under **Set up a provider**.
5. Paste the key and press **Save provider**.
6. Press **Test key & fetch models**. A successful test lists the models the key
   can use.

The verified default is `gemini-3.5-flash-lite`. If a model is retired or busy,
use the preset list or the fetched list. The router tries a short fallback list
before giving up on Gemini, and remembers the last model that answered so it
does not retry a busy model first on every launch.

A Gemini app subscription is separate from an AI Studio API key.

## OpenAI / ChatGPT, including GPT-6.2 Astra

1. Open <https://platform.openai.com/api-keys> and sign in to the OpenAI
   **platform** account (not the ChatGPT subscription page).
2. Add billing or credits if the account requires it.
3. Create a secret key and copy it once.
4. In Snugger: **Settings → Intelligence → Set up a provider → ChatGPT**.
5. Paste the key, press **Save provider**, then **Test key & fetch models**.
6. Choose `gpt-6.2-astra` from the preset list, or type the exact model ID shown
   by the test.

`gpt-6.2-astra` is OpenAI's current high-capability model. It is more expensive
than the mini models, so use it for hard coding or analysis and keep a cheaper
model for everyday chat if cost matters. If the model is not enabled on your
account, the test will show the exact error; pick another model from the fetched
list instead.

The ChatGPT Plus subscription and the API are separate products. A subscription
does not create an API key and does not pay for API tokens.

## Anthropic / Claude

1. Open <https://console.anthropic.com/settings/keys>.
2. Create a key and copy it.
3. In Snugger: **Settings → Intelligence → Set up a provider → Claude**.
4. Paste the key, save, and test.

The default model is `claude-sonnet-4-20250514`. Use **Test key & fetch models**
to see what the account can use. A Claude app plan is separate from API billing.

## OpenRouter

OpenRouter is useful when you want one key and many models.

1. Open <https://openrouter.ai/keys>.
2. Create a key and add credits if required.
3. In Snugger: **Settings → Intelligence → Set up a provider → OpenRouter**.
4. Paste the key, save, and press **Test key & fetch models**.
5. Pick a model from the fetched list, for example an OpenAI or Anthropic model.

OpenRouter model IDs look like `openai/gpt-6.2-astra` or
`anthropic/claude-sonnet-4`. The fetched list is authoritative. OpenRouter may
add a small routing fee on top of the model price.

## xAI, DeepSeek, Mistral and Groq

These providers have their own OpenAI-compatible endpoints, so they do not need
OpenRouter. The steps are the same:

1. Create an API key in the provider's console:
   - xAI: <https://console.x.ai/>
   - DeepSeek: <https://platform.deepseek.com/api_keys>
   - Mistral: <https://console.mistral.ai/api-keys>
   - Groq: <https://console.groq.com/keys>
2. In Snugger: **Settings → Intelligence → Set up a provider**, choose the
   provider, paste the key, and save.
3. Press **Test key & fetch models** and choose a model from the fetched list.

Example defaults are `grok-4` for xAI, `deepseek-chat` for DeepSeek,
`mistral-large-latest` for Mistral and `llama-3.3-70b-versatile` for Groq. Model
names change; the fetched list is authoritative. These are hosted services and
follow the same cloud/private/offline network policy as the other hosted
providers. A consumer chat subscription is separate from API billing.

## Ollama (fully local)

1. Install Ollama from <https://ollama.com/download>.
2. In a terminal: `ollama pull llama3.2` (or another model).
3. Make sure the server is running: `ollama serve`.
4. In Snugger: **Settings → Intelligence → Set up a provider → Local model**.
5. Keep the base URL `http://localhost:11434/v1`, choose the model, and save.

No key is needed. Ollama traffic stays on the laptop. This is the option to use
with **Allow cloud AI providers** switched off.

## Custom OpenAI-compatible endpoint

Use this for a self-hosted gateway, LM Studio, vLLM or another compatible
server. Set the base URL (for example `http://localhost:1234/v1`), the model ID
and a key only if the server requires one. A localhost or `.local` URL is treated
as local when cloud AI is off; a remote URL is treated as cloud.

## Environment variables

Instead of saving a key in the app, you can set one of these before launching:

```
GEMINI_API_KEY
OPENAI_API_KEY
ANTHROPIC_API_KEY
OPENROUTER_API_KEY
XAI_API_KEY
DEEPSEEK_API_KEY
MISTRAL_API_KEY
GROQ_API_KEY
OLLAMA_API_KEY
CUSTOM_API_KEY
```

DPAPI storage in Settings is safer for a normal desktop install because the key
does not sit in your shell history or environment.

## Testing and troubleshooting

- **401 / 403** — wrong key, revoked key, or the account cannot use that model.
- **404** — the model ID is retired or unavailable. Fetch the model list and
  choose a current ID.
- **429** — rate limit or no credits. Wait, add credits, or use another provider.
- **5xx** — the provider is busy. Auto mode tries the next provider.
- **Connection error** — check the internet connection, VPN, proxy or local
  Ollama server.
- **Test works but chat fails** — the model may not support tool calling. Choose
  a model with function/tool support, or use a provider that does.

Keys are never written to the repository, the SQLite database or the logs. The
settings page only shows a masked placeholder after a key is saved.
