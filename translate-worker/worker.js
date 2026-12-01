// g1k-translate: batch EN->ZH translation via Workers AI binding.
// POST /translate  header: x-g1k-token: <shared secret>
// body: {"texts": ["...", ...], "engine": "m2m100" | "llama"}
// returns: {"translations": ["...", ...]}
const M2M = "@cf/meta/m2m100-1.2b";
const LLAMA = "@cf/meta/llama-3.3-70b-instruct-fp8-fast";

async function translateOne(env, engine, text) {
  const t = (text || "").slice(0, 500);
  if (!t.trim()) return "";
  if (engine === "llama") {
    const r = await env.AI.run(LLAMA, {
      messages: [
        { role: "system", content: "You are a translator. Translate the user's English text into natural, fluent Simplified Chinese. Keep proper nouns, product names and technical terms in their original form when that reads better. Output ONLY the translation, no explanations, no quotes." },
        { role: "user", content: t },
      ],
      max_tokens: 512,
    });
    return (r && r.response ? String(r.response) : "").trim();
  }
  const r = await env.AI.run(M2M, { text: t, source_lang: "en", target_lang: "zh" });
  return (r && r.translated_text ? String(r.translated_text) : "").trim();
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== "POST" || url.pathname !== "/translate") {
      return new Response("not found", { status: 404 });
    }
    if (!env.TRANSLATE_TOKEN || request.headers.get("x-g1k-token") !== env.TRANSLATE_TOKEN) {
      return new Response("unauthorized", { status: 401 });
    }
    let body;
    try { body = await request.json(); } catch { return new Response("bad json", { status: 400 }); }
    const texts = Array.isArray(body.texts) ? body.texts : [];
    // Default engine is llama: 2026-12-01 A/B test on 5 real repo descriptions
    // showed m2m100 mistranslating idioms ("get up and running", "self-hosted"),
    // while llama-3.3-70b was fluent on all 5. m2m100 remains selectable.
    const engine = body.engine === "m2m100" ? "m2m100" : "llama";
    const out = [];
    for (const t of texts) {
      try { out.push(await translateOne(env, engine, String(t ?? ""))); }
      catch (e) { out.push(""); }
    }
    return Response.json({ engine, translations: out });
  },
};
