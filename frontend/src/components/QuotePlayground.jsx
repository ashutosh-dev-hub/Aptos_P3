import React, { useState } from "react";
import { api } from "../api";

const DEFAULT_CART = [
  { sku: "shirt", category: "apparel", qty: 2, unit_price_minor: 2000 },
  { sku: "cap", category: "acc", qty: 1, unit_price_minor: 1000 },
];

export default function QuotePlayground({ onQuoteCreated }) {
  const [customerId, setCustomerId] = useState("cust-101");
  const [branchId, setBranchId] = useState("branch-4");
  const [cartJson, setCartJson] = useState(JSON.stringify(DEFAULT_CART, null, 2));
  const [quote, setQuote] = useState(null);
  const [err, setErr] = useState("");

  async function handlePrice(e) {
    e.preventDefault();
    setErr("");
    try {
      const lines = JSON.parse(cartJson);
      const res = await api.createQuote({ customer_id: customerId, branch_id: branchId, lines });
      setQuote(res);
      onQuoteCreated(res.quote_id);
    } catch (ex) {
      setErr(ex.message);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={handlePrice} className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
        <h2 className="text-lg font-semibold text-white">Price Cart (Read-Only Quote)</h2>
        <div className="grid grid-cols-2 gap-3">
          <input
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-sm text-slate-200"
            placeholder="Customer ID"
          />
          <input
            value={branchId}
            onChange={(e) => setBranchId(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded px-3 py-1.5 text-sm text-slate-200"
            placeholder="Branch ID"
          />
        </div>
        <textarea
          value={cartJson}
          onChange={(e) => setCartJson(e.target.value)}
          rows={10}
          className="w-full font-mono text-xs bg-slate-950 border border-slate-800 rounded-lg p-3 text-sky-300"
        />
        {err && <p className="text-xs text-rose-400">{err}</p>}
        <button
          type="submit"
          className="px-4 py-2 bg-sky-600 hover:bg-sky-500 text-white text-sm font-medium rounded-lg transition"
        >
          Compute Best-Price Quote
        </button>
      </form>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
        <h2 className="text-lg font-semibold text-white">Quote Result & Explanation Trace</h2>
        {!quote ? (
          <p className="text-sm text-slate-500">Submit a cart to view deterministic pricing and trace.</p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
                <div className="text-xs text-slate-400">Subtotal</div>
                <div className="text-lg font-mono text-white">${(quote.subtotal_minor / 100).toFixed(2)}</div>
              </div>
              <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
                <div className="text-xs text-slate-400">Discount</div>
                <div className="text-lg font-mono text-emerald-400">-${(quote.discount_minor / 100).toFixed(2)}</div>
              </div>
              <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
                <div className="text-xs text-slate-400">Total (v{quote.version_id})</div>
                <div className="text-lg font-mono font-bold text-indigo-300">${(quote.total_minor / 100).toFixed(2)}</div>
              </div>
            </div>

            <div className="text-xs font-mono text-slate-400">Quote ID: {quote.quote_id}</div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1">Line Allocations (Exact Sum)</h3>
              <div className="space-y-1">
                {quote.line_allocations.map((l) => (
                  <div key={l.line_id} className="flex justify-between text-xs bg-slate-950 px-3 py-1.5 rounded border border-slate-800">
                    <span>{l.qty}x {l.sku}</span>
                    <span className="font-mono">
                      gross {l.gross_minor} − disc {l.discount_minor} = net {l.net_minor}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1">Trace</h3>
              <pre className="text-xs font-mono bg-slate-950 border border-slate-800 rounded-lg p-3 overflow-x-auto text-slate-300">
                {JSON.stringify(quote.trace, null, 2)}
              </pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
