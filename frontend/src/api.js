const BASE = "";
const ADMIN_KEY = "aptos-admin-secret";

async function req(path, opts = {}) {
  const { headers, ...rest } = opts;
  const res = await fetch(`${BASE}${path}`, {
    ...rest,
    headers: { "Content-Type": "application/json", ...(headers || {}) },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

export const api = {
  health: () => req("/health"),
  listVersions: () => req("/api/v1/rules/versions"),
  createVersion: (body) =>
    req("/api/v1/rules/versions", {
      method: "POST",
      headers: { "X-Admin-Key": ADMIN_KEY },
      body: JSON.stringify(body),
    }),
  publishVersion: (id) =>
    req(`/api/v1/rules/versions/${id}/publish`, {
      method: "POST",
      headers: { "X-Admin-Key": ADMIN_KEY },
    }),
  createQuote: (body) => req("/api/v1/quotes", { method: "POST", body: JSON.stringify(body) }),
  replayQuote: (id) => req(`/api/v1/quotes/${id}/replay`),
  reserveOrder: (body) => req("/api/v1/orders/reserve", { method: "POST", body: JSON.stringify(body) }),
  confirmOrder: (id) => req(`/api/v1/orders/${id}/confirm`, { method: "POST" }),
  simulate: (body) =>
    req("/api/v1/simulations", {
      method: "POST",
      headers: { "X-Admin-Key": ADMIN_KEY },
      body: JSON.stringify(body),
    }),
};
