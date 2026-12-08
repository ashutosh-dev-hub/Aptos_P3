import React, { useEffect, useState } from "react";
import { api } from "./api";
import RuleManager from "./components/RuleManager";
import QuotePlayground from "./components/QuotePlayground";
import ReplayInspector from "./components/ReplayInspector";
import SimulationPanel from "./components/SimulationPanel";

export default function App() {
  const [tab, setTab] = useState("quote");
  const [health, setHealth] = useState(null);
  const [versions, setVersions] = useState([]);
  const [lastQuoteId, setLastQuoteId] = useState("");

  async function refresh() {
    try {
      const [h, v] = await Promise.all([api.health(), api.listVersions()]);
      setHealth(h);
      setVersions(v);
    } catch {
      // backend may not be running in static preview
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  const tabs = [
    { id: "quote", label: "Quote & Trace" },
    { id: "rules", label: "Rules & Versions" },
    { id: "replay", label: "Audit Replay" },
    { id: "sim", label: "Draft Simulation" },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/60 backdrop-blur">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
          <div>
            <h1 className="text-xl font-bold text-white tracking-tight">Aptos Promotion & Pricing Engine</h1>
            <p className="text-xs text-slate-400">Deterministic Branch-and-Bound · Atomic Versioning · Exact-Sum Spread</p>
          </div>
          {health && (
            <div className="flex items-center gap-3 text-xs font-mono">
              <span className="px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Active v{health.active_version_id} ({health.active_rules_count} rules)
              </span>
              <span className="text-slate-500">{health.replica_id}</span>
            </div>
          )}
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-6 space-y-6">
        <div className="flex gap-2 border-b border-slate-800 pb-3">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition ${
                tab === t.id ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white hover:bg-slate-800"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === "quote" && <QuotePlayground onQuoteCreated={(id) => setLastQuoteId(id)} />}
        {tab === "rules" && <RuleManager versions={versions} onRefresh={refresh} />}
        {tab === "replay" && <ReplayInspector initialQuoteId={lastQuoteId} />}
        {tab === "sim" && <SimulationPanel versions={versions} />}
      </main>
    </div>
  );
}
