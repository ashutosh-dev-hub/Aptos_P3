import React, { useState } from "react";
import { api } from "../api";

const SAMPLE_RULES = [
  {
    rule_id: "X",
    name: "Buy 2 Shirts Get Cap Free",
    rule_type: "buy_x_get_y",
    buy_target_type: "item",
    buy_target_id: "shirt",
    buy_qty: 2,
    get_target_type: "item",
    get_target_id: "cap",
    get_qty: 1,
    priority: 10,
  },
  {
    rule_id: "Y",
    name: "40% Off Shirts",
    rule_type: "percentage_off",
    target_type: "item",
    target_id: "shirt",
    percent: 40,
    priority: 5,
  },
];

export default function RuleManager({ versions, onRefresh }) {
  const [jsonText, setJsonText] = useState(JSON.stringify(SAMPLE_RULES, null, 2));
  const [createdBy, setCreatedBy] = useState("marketing");
  const [statusMsg, setStatusMsg] = useState("");
  const [err, setErr] = useState("");

  async function handleCreate(e) {
    e.preventDefault();
    setErr("");
    setStatusMsg("");
    try {
      const rules = JSON.parse(jsonText);
      const res = await api.createVersion({ created_by: createdBy, rules });
      setStatusMsg(`Created Draft v${res.version_id} (${res.rule_count} rules)`);
      onRefresh();
    } catch (ex) {
      setErr(ex.message);
    }
  }

  async function handlePublish(id) {
    setErr("");
    setStatusMsg("");
    try {
      const res = await api.publishVersion(id);
      setStatusMsg(`Atomically published v${res.version_id} (${res.active_rules} active rules)`);
      onRefresh();
    } catch (ex) {
      setErr(ex.message);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={handleCreate} className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Create Rule Version (JSON)</h2>
          <input
            value={createdBy}
            onChange={(e) => setCreatedBy(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded px-2.5 py-1 text-sm text-slate-200 w-36"
            placeholder="Author"
          />
        </div>
        <textarea
          value={jsonText}
          onChange={(e) => setJsonText(e.target.value)}
          rows={14}
          className="w-full font-mono text-xs bg-slate-950 border border-slate-800 rounded-lg p-3 text-emerald-300 focus:outline-none focus:border-indigo-500"
        />
        {err && <p className="text-xs text-rose-400">{err}</p>}
        {statusMsg && <p className="text-xs text-emerald-400">{statusMsg}</p>}
        <button
          type="submit"
          className="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium rounded-lg transition"
        >
          Save Draft Version
        </button>
      </form>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-3">
        <h2 className="text-lg font-semibold text-white">Rule Versions</h2>
        <div className="space-y-2 max-h-96 overflow-y-auto">
          {versions.map((v) => (
            <div
              key={v.version_id}
              className="flex items-center justify-between bg-slate-950 border border-slate-800 rounded-lg px-4 py-3"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono font-semibold text-white">v{v.version_id}</span>
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                      v.status === "PUBLISHED"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : v.status === "DRAFT"
                        ? "bg-amber-500/20 text-amber-300"
                        : "bg-slate-700 text-slate-300"
                    }`}
                  >
                    {v.status}
                  </span>
                  <span className="text-xs text-slate-400">{v.rule_count} rules</span>
                </div>
                <p className="text-xs text-slate-500 font-mono mt-1">
                  by {v.created_by} · {v.checksum.slice(0, 12)}
                </p>
              </div>
              {v.status !== "PUBLISHED" && (
                <button
                  onClick={() => handlePublish(v.version_id)}
                  className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium rounded-lg transition"
                >
                  Publish
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
