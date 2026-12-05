const ALLOWED_ORIGIN = "https://raymondovich-cloud.github.io";
const MAX_BYTES = 15 * 1024 * 1024;
const TTL_SECONDS = 30 * 24 * 60 * 60;
const EXPECTED = new Set(["BTCUSDT:15m","BTCUSDT:1h","ETHUSDT:15m","ETHUSDT:1h","SOLUSDT:15m","SOLUSDT:1h"]);

function cors(origin) {
  return {
    "Access-Control-Allow-Origin": origin === ALLOWED_ORIGIN ? origin : "null",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin"
  };
}

function json(data, status, origin, extra = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      ...cors(origin),
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extra
    }
  });
}

function validId(id) {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin") || "";

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors(origin) });
    }

    if (url.pathname === "/health" && request.method === "GET") {
      return json({ ok: true, service: "market-data-share", storage: "Cloudflare Workers KV" }, 200, origin);
    }

    if (url.pathname === "/api/share" && request.method === "POST") {
      if (origin !== ALLOWED_ORIGIN) return json({ error: "Origin not allowed" }, 403, origin);

      const contentLength = Number(request.headers.get("Content-Length") || 0);
      if (contentLength > MAX_BYTES) return json({ error: "Payload exceeds 15 MiB limit" }, 413, origin);

      let body;
      try {
        body = await request.json();
      } catch {
        return json({ error: "Invalid JSON" }, 400, origin);
      }

      const encoded = JSON.stringify(body);
      const size = new TextEncoder().encode(encoded).byteLength;
      if (size > MAX_BYTES) return json({ error: "Payload exceeds 15 MiB limit" }, 413, origin);

      if (!body || !Array.isArray(body.datasets) || body.datasets.length !== 6) {
        return json({ error: "Exactly six datasets are required" }, 400, origin);
      }

      const seen = new Set();
      const datasets = [];

      for (const item of body.datasets) {
        if (!item || typeof item.symbol !== "string" || typeof item.interval !== "string") {
          return json({ error: "Invalid dataset descriptor" }, 400, origin);
        }

        const key = item.symbol + ":" + item.interval;
        if (!EXPECTED.has(key) || seen.has(key)) return json({ error: "Unexpected or duplicate dataset: " + key }, 400, origin);
        if (typeof item.csv !== "string" || item.csv.length === 0) return json({ error: "Missing CSV for " + key }, 400, origin);
        if (item.csv.length > 5 * 1024 * 1024) return json({ error: "CSV too large for " + key }, 413, origin);
        if (item.quarantine_csv !== undefined && typeof item.quarantine_csv !== "string") {
          return json({ error: "Invalid quarantine CSV for " + key }, 400, origin);
        }

        datasets.push({
          symbol: item.symbol,
          interval: item.interval,
          expected: Number(item.expected) || 0,
          received: Number(item.received) || 0,
          missing: Number(item.missing) || 0,
          duplicates: Number(item.duplicates) || 0,
          valid_count: Number(item.valid_count) || 0,
          invalid_count: Number(item.invalid_count) || 0,
          page_count: Number(item.page_count) || 0,
          start: String(item.start || ""),
          end: String(item.end || ""),
          csv: item.csv,
          quarantine_csv: item.quarantine_csv || ""
        });
        seen.add(key);
      }

      if (seen.size !== EXPECTED.size) return json({ error: "Dataset matrix is incomplete" }, 400, origin);

      const id = crypto.randomUUID();
      const record = {
        schema_version: 1,
        source: "Bybit V5 public linear market API",
        created_at: new Date().toISOString(),
        expires_in_days: 30,
        days: Number(body.days) || null,
        datasets
      };

      await env.SHARES.put("share:" + id, JSON.stringify(record), {
        expirationTtl: TTL_SECONDS,
        metadata: { created_at: record.created_at, datasets: 6, schema_version: 1 }
      });

      return json({
        ok: true,
        id,
        url: new URL("/share/" + id, request.url).toString(),
        expires_at: new Date(Date.now() + TTL_SECONDS * 1000).toISOString(),
        bytes: size
      }, 201, origin);
    }

    const match = url.pathname.match(/^\/share\/([0-9a-f-]{36})$/i);
    if (match && request.method === "GET") {
      if (!validId(match[1])) return json({ error: "Invalid share id" }, 400, origin);

      const value = await env.SHARES.get("share:" + match[1]);
      if (!value) return json({ error: "Share not found or expired" }, 404, origin);

      const headers = {
        ...cors(origin),
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"
      };

      if (url.searchParams.get("download") === "1") {
        headers["Content-Disposition"] = 'attachment; filename="bybit-market-data-' + match[1] + '.json"';
      }

      return new Response(value, { status: 200, headers });
    }

    return json({ error: "Not found" }, 404, origin);
  }
};