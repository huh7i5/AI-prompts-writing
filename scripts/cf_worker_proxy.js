/**
 * Optional self-hosted Cloudflare Worker CORS proxy for AI-prompts-writing Web BYOK mode.
 *
 * Deploy ONLY to YOUR OWN Cloudflare Workers account if your chosen OpenAI-compatible
 * provider blocks direct browser CORS requests. API keys are passed directly from your
 * browser to your chosen upstream host and are NEVER logged or stored.
 */

const ALLOWED_UPSTREAM_HOSTS = new Set([
  "api.deepseek.com",
  "api.openai.com",
  "api.moonshot.cn",
  "dashscope.aliyuncs.com",
  "api.siliconflow.cn",
  "openrouter.ai",
]);

function corsHeaders(origin) {
  return {
    "Access-Control-Allow-Origin": origin || "*",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Target-Url",
    "Access-Control-Max-Age": "86400",
  };
}

export default {
  async fetch(request) {
    const origin = request.headers.get("Origin") || "*";
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(origin) });
    }
    if (request.method !== "POST") {
      return new Response("Method Not Allowed", { status: 405, headers: corsHeaders(origin) });
    }

    const targetRaw = request.headers.get("X-Target-Url") || "https://api.deepseek.com/v1/chat/completions";
    let targetUrl;
    try {
      targetUrl = new URL(targetRaw);
    } catch {
      return new Response("Invalid X-Target-Url", { status: 400, headers: corsHeaders(origin) });
    }

    if (targetUrl.protocol !== "https:" || !ALLOWED_UPSTREAM_HOSTS.has(targetUrl.hostname)) {
      return new Response("Upstream host not in allowlist", { status: 403, headers: corsHeaders(origin) });
    }

    const upstreamHeaders = new Headers();
    upstreamHeaders.set("Content-Type", request.headers.get("Content-Type") || "application/json");
    const auth = request.headers.get("Authorization");
    if (auth) upstreamHeaders.set("Authorization", auth);

    const upstreamResp = await fetch(targetUrl.toString(), {
      method: "POST",
      headers: upstreamHeaders,
      body: request.body,
    });

    const respHeaders = new Headers(upstreamResp.headers);
    for (const [k, v] of Object.entries(corsHeaders(origin))) {
      respHeaders.set(k, v);
    }
    return new Response(upstreamResp.body, {
      status: upstreamResp.status,
      headers: respHeaders,
    });
  },
};
