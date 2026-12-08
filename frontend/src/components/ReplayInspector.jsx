import React, { useState } from "react";
import { api } from "../api";

export default function ReplayInspector({ initialQuoteId }) {
  const [quoteId, setQuoteId] = useState(initialQuoteId || "");
  const [replay, setReplay] = useState(null);
  const [err, setErr] = useState("");

  async function handleReplay(e) {
    e.preventDefault();
    setErr("");
    try {
      const res = await api.replayQuote(quoteId.trim());
      setReplay(res);
    } catch (ex) {
      setErr(ex.message);
    }
  }

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
      <h2 className="text-lg font-semibold text-white">Audit Replay (GET /quotes/&#123;id&#125;/replay)</h2>
      <form onSubmit={handleReplay} className="flex gap-3">
        <input
          value={quoteId}
          onChange={(e) => setQuoteId(e.target.value)}
          placeholder="Enter Quote UUID"
          className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm font-mono text-slate-200"
        />
        <button
          type="submit"
          className="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium rounded-lg"
        >
          Replay Quote
        </button>
      </form>
      {err && <p className="text-xs text-rose-400">{err}</p>}
      {replay && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <span
              className={`px-3 py-1 rounded-full text-xs font-semibold ${
                replay.matches_original ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"
              }`}
            >
              {replay.matches_original ? "EXACT MATCH" : "MISMATCH"}
            </span>
            <span className="text-xs font-mono text-slate-400">
              Version v{replay.version_id} · Original: {replay.original_total_minor} · Replayed: {replay.replayed_total_minor}
            </span>
          </div>
          <pre className="text-xs font-mono bg-slate-950 border border-slate-800 rounded-lg p-3 overflow-x-auto text-slate-300">
            {JSON.stringify(replay.replayed_trace, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
