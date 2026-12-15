/**
 * Major LLM providers connectable by API key from an instructor profile.
 * Pure request-shaping + fetch logic (fetch is injectable for tests).
 * Keys are handled only here and in the route; error messages are scrubbed
 * so a provider response can never leak the key back to the client.
 */

export const LLM_PROVIDERS = {
  openai: {
    id: 'openai', label: 'OpenAI', defaultModel: 'gpt-4o-mini',
    keyHint: 'sk-…', docs: 'platform.openai.com/api-keys',
    blurb: 'GPT models via the OpenAI API.',
  },
  anthropic: {
    id: 'anthropic', label: 'Anthropic (Claude)', defaultModel: 'claude-3-5-sonnet-latest',
    keyHint: 'sk-ant-…', docs: 'console.anthropic.com/settings/keys',
    blurb: 'Claude models via the Anthropic API.',
  },
  google: {
    id: 'google', label: 'Google Gemini', defaultModel: 'gemini-1.5-flash',
    keyHint: 'AIza…', docs: 'aistudio.google.com/apikey',
    blurb: 'Gemini models via the Google AI API.',
  },
  groq: {
    id: 'groq', label: 'Groq', defaultModel: 'llama-3.3-70b-versatile',
    keyHint: 'gsk_…', docs: 'console.groq.com/keys',
    blurb: 'Fast open-weight inference (Llama etc.), OpenAI-compatible.',
  },
  openrouter: {
    id: 'openrouter', label: 'OpenRouter', defaultModel: 'openai/gpt-4o-mini',
    keyHint: 'sk-or-…', docs: 'openrouter.ai/keys',
    blurb: 'One key for 300+ models from every major lab.',
  },
};

export function providerMetaList() {
  return Object.values(LLM_PROVIDERS).map(({ id, label, defaultModel, keyHint, docs, blurb }) => ({ id, label, defaultModel, keyHint, docs, blurb }));
}

export function getProvider(id) {
  return LLM_PROVIDERS[String(id || '')] || null;
}

function scrub(text, apiKey) {
  let out = String(text || '').slice(0, 300);
  if (apiKey) out = out.split(apiKey).join('…');
  return out;
}

async function readJsonSafe(res) {
  try { return await res.json(); } catch { return {}; }
}

/** Live ping: list models with the key. Never throws; never echoes the key. */
export async function testProviderKey(providerId, apiKey, fetchImpl = fetch) {
  const provider = getProvider(providerId);
  if (!provider) return { ok: false, status: 0, error: 'Unknown provider' };
  try {
    let res;
    if (providerId === 'anthropic') {
      res = await fetchImpl('https://api.anthropic.com/v1/models', {
        headers: { 'x-api-key': apiKey, 'anthropic-version': '2023-06-01' },
      });
    } else if (providerId === 'google') {
      res = await fetchImpl(`https://generativelanguage.googleapis.com/v1beta/models?key=${encodeURIComponent(apiKey)}`);
    } else if (providerId === 'groq') {
      res = await fetchImpl('https://api.groq.com/openai/v1/models', { headers: { authorization: `Bearer ${apiKey}` } });
    } else if (providerId === 'openrouter') {
      res = await fetchImpl('https://openrouter.ai/api/v1/models', { headers: { authorization: `Bearer ${apiKey}` } });
    } else {
      res = await fetchImpl('https://api.openai.com/v1/models', { headers: { authorization: `Bearer ${apiKey}` } });
    }
    return { ok: res.ok, status: res.status, ...(res.ok ? {} : { error: `Provider returned ${res.status}` }) };
  } catch (e) {
    return { ok: false, status: 0, error: scrub(`Could not reach provider: ${e?.message || 'network error'}`, apiKey) };
  }
}

/**
 * One real generation call with the saved key. Throws an Error with a
 * scrubbed message on provider/network failure (route maps it to 502).
 */
/**
 * @param {string} providerId
 * @param {string} apiKey
 * @param {{ prompt?: string, system?: string, model?: string }} [opts]
 * @param {typeof fetch} [fetchImpl]
 */
export async function generateWithProvider(providerId, apiKey, { prompt, system = '', model } = {}, fetchImpl = fetch) {
  const provider = getProvider(providerId);
  if (!provider) throw new Error('Unknown provider');
  const useModel = String(model || '').trim() || provider.defaultModel;
  const userText = String(prompt || '').trim();
  if (!userText) throw new Error('A prompt is required');
  try {
    if (providerId === 'anthropic') {
      const res = await fetchImpl('https://api.anthropic.com/v1/messages', {
        method: 'POST',
        headers: { 'content-type': 'application/json', 'x-api-key': apiKey, 'anthropic-version': '2023-06-01' },
        body: JSON.stringify({
          model: useModel, max_tokens: 1024,
          ...(system ? { system } : {}),
          messages: [{ role: 'user', content: userText }],
        }),
      });
      const data = await readJsonSafe(res);
      if (!res.ok) throw new Error(`Anthropic returned ${res.status}: ${scrub(data?.error?.message || 'request failed', apiKey)}`);
      const text = (data?.content || []).filter((b) => b?.type === 'text').map((b) => b.text).join('').trim();
      return { text, model: data?.model || useModel };
    }
    if (providerId === 'google') {
      const res = await fetchImpl(`https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(useModel)}:generateContent?key=${encodeURIComponent(apiKey)}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          ...(system ? { systemInstruction: { parts: [{ text: system }] } } : {}),
          contents: [{ parts: [{ text: userText }] }],
        }),
      });
      const data = await readJsonSafe(res);
      if (!res.ok) throw new Error(`Google Gemini returned ${res.status}: ${scrub(data?.error?.message || 'request failed', apiKey)}`);
      const parts = data?.candidates?.[0]?.content?.parts || [];
      const text = parts.map((p) => p?.text || '').join('').trim();
      return { text, model: useModel };
    }
    const base = providerId === 'groq' ? 'https://api.groq.com/openai/v1'
      : providerId === 'openrouter' ? 'https://openrouter.ai/api/v1'
      : 'https://api.openai.com/v1';
    const res = await fetchImpl(`${base}/chat/completions`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({
        model: useModel,
        messages: [
          ...(system ? [{ role: 'system', content: system }] : []),
          { role: 'user', content: userText },
        ],
      }),
    });
    const data = await readJsonSafe(res);
    if (!res.ok) throw new Error(`${provider.label} returned ${res.status}: ${scrub(data?.error?.message || 'request failed', apiKey)}`);
    const text = String(data?.choices?.[0]?.message?.content || '').trim();
    return { text, model: data?.model || useModel };
  } catch (e) {
    throw new Error(scrub(e?.message || 'Generation failed', apiKey));
  }
}
