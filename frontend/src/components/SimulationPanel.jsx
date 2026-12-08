import React, { useState } from "react";
import { api } from "../api";

export default function SimulationPanel({ versions }) {
  const [draftId, setDraftId] = useState("");
  const [lookbackDays, setLookbackDays] = useState(7);
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");

  async function handleSimulate(e) {
    e.preventDefault();
    setErr("");
    try {
      const res = await api.simulate({
        draft_version_id: Number(draftId),
        lookback_days: Number(lookbackDays),
      });
      setResult(res);
    } catch (ex) {
      setErr(ex.message);
    }
  }

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
      <h2 className="text-lg font-semibold text-white">Level 3: Draft Rule Simulation</h2>
      <form onSubmit={handleSimulate} className="flex flex-wrap gap-3 items-center">
        <select
          value={draftId}
          onChange={(e) => setDraftId(e.target.value)}
          className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm text-slate-200"
        >
          <option value="">Select Rule Version...</option>
          {versions.map((v) => (
            <option key={v.version_id} value={v.version_id}>
              v{v.version_id} ({v.status} · {v.rule_count} rules)
            </option>
          ))}
        </select>
        <input
          type="number"
          value={lookbackDays}
          onChange={(e) => setLookbackDays(e.target.value)}
          min={1}
          max={90}
          className="w-28 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm text-slate-200"
        />
        <span className="text-xs text-slate-400">days lookback</span>
        <button
          type="submit"
          disabled={!draftId}
          className="px-4 py-2 bg-purple-600 hover:bg-purple-500 disabled:opacity-40 text-white text-sm font-medium rounded-lg"
        >
          Run Simulation
        </button>
      </form>
      {err && <p className="text-xs text-rose-400">{err}</p>}
      {result && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
            <div className="text-xs text-slate-400">Quotes Evaluated</div>
            <div className="text-lg font-mono text-white">{result.quotes_evaluated}</div>
          </div>
          <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
            <div className="text-xs text-slate-400">Baseline Revenue</div>
            <div className="text-lg font-mono text-white">${(result.baseline_total_minor / 100).toFixed(2)}</div>
          </div>
          <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
            <div className="text-xs text-slate-400">Simulated Revenue</div>
            <div className="text-lg font-mono text-sky-300">${(result.simulated_total_minor / 100).toFixed(2)}</div>
          </div>
          <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
            <div className="text-xs text-slate-400">Delta ({result.affected_quotes} affected)</div>
            <div className="text-lg font-mono text-amber-300">${(result.total_delta_minor / 100).toFixed(2)}</div>
          </div>
        </div>
      )}
    </div>
  );
}
