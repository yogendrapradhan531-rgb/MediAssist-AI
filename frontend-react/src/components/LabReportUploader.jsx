import { useRef, useState } from "react";
import { Upload, X, CheckCircle2, AlertTriangle, FilePlus2 } from "lucide-react";
import { api } from "../lib/api";

const MAX_FILES = 10;
const MAX_MB = 10;
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.tif,.tiff,.webp";

// Local date (not UTC) so "today" is selectable in every timezone.
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
let nextKey = 1;

/**
 * Lets a patient pick several lab reports, mark each as a current or previous report,
 * optionally give the date printed on it, and upload them in one go.
 */
export default function LabReportUploader({ patientId, accessCode, onUploaded }) {
  const [items, setItems] = useState([]); // { key, file, type, date }
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  const addFiles = (fileList) => {
    setResults(null);
    const incoming = Array.from(fileList || []);
    const room = Math.max(MAX_FILES - items.length, 0);
    setError(incoming.length > room ? `You can upload up to ${MAX_FILES} files at a time.` : null);
    if (room > 0 && incoming.length > 0) {
      const accepted = incoming.slice(0, room).map((file) => ({ key: nextKey++, file, type: "current", date: "" }));
      setItems((current) => [...current, ...accepted].slice(0, MAX_FILES));
    }
    if (inputRef.current) inputRef.current.value = "";
  };

  const update = (key, patch) => setItems((all) => all.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  const remove = (key) => setItems((all) => all.filter((it) => it.key !== key));

  const hasTooBig = items.some((it) => it.file.size > MAX_MB * 1024 * 1024);

  const upload = async () => {
    if (!items.length || hasTooBig) return;
    const sent = items;
    setBusy(true);
    setError(null);
    try {
      const res = await api.uploadLabReports(patientId, accessCode, sent);
      setResults(res.results);
      // Results come back in the same order as the files; keep only failed ones for a retry.
      setItems(sent.filter((_, i) => !res.results[i]?.ok));
      if (res.uploaded > 0) onUploaded?.(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border border-dashed border-slate-300 rounded-lg p-4">
      <p className="text-sm font-semibold text-slate-700 mb-1 flex items-center gap-1.5">
        <Upload size={14} /> Lab reports (optional)
      </p>
      <p className="text-xs text-slate-500 mb-3">
        Add your latest reports and any older ones. Mark each as current or previous and add the date printed on it,
        so the doctor can compare. PDF or photos, up to {MAX_MB} MB each.
      </p>

      <label
        className={`inline-flex items-center gap-1.5 text-xs font-semibold text-blue-900 border border-blue-200 bg-blue-50 hover:bg-blue-100 rounded-lg px-3 py-1.5 cursor-pointer ${busy ? "pointer-events-none opacity-50" : ""}`}
      >
        <FilePlus2 size={14} /> Choose files
        <input
          ref={inputRef}
          type="file"
          multiple
          disabled={busy}
          accept={ACCEPT}
          onChange={(e) => addFiles(e.target.files)}
          className="sr-only"
        />
      </label>

      {items.length > 0 && (
        <ul className="mt-3 space-y-2">
          {items.map((it) => {
            const big = it.file.size > MAX_MB * 1024 * 1024;
            return (
              <li key={it.key} className="border border-slate-200 rounded-lg p-2.5 text-xs">
                <div className="flex justify-between items-start gap-2 mb-2">
                  <span className="font-medium text-slate-700 break-all">
                    {it.file.name}{" "}
                    <span className={big ? "text-red-600" : "text-slate-400"}>
                      ({(it.file.size / (1024 * 1024)).toFixed(1)} MB{big ? " — too large" : ""})
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => remove(it.key)}
                    aria-label={`Remove ${it.file.name}`}
                    className="text-slate-400 hover:text-red-600 shrink-0"
                  >
                    <X size={14} />
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <label className="block">
                    <span className="block text-slate-500 mb-0.5">Report is</span>
                    <select
                      value={it.type}
                      onChange={(e) => update(it.key, { type: e.target.value })}
                      className="input text-xs py-1.5"
                    >
                      <option value="current">Current (recent)</option>
                      <option value="previous">Previous (older)</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="block text-slate-500 mb-0.5">Report date (optional)</span>
                    <input
                      type="date"
                      max={today()}
                      value={it.date}
                      onChange={(e) => update(it.key, { date: e.target.value })}
                      className="input text-xs py-1.5"
                    />
                  </label>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {items.length > 0 && (
        <button
          type="button"
          onClick={upload}
          disabled={busy || hasTooBig}
          className="mt-3 text-xs font-semibold bg-slate-700 hover:bg-slate-800 disabled:opacity-50 text-white px-3 py-2 rounded-lg"
        >
          {busy
            ? "Uploading & reading text…"
            : `Upload ${items.length} report${items.length > 1 ? "s" : ""}`}
        </button>
      )}

      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}

      {results && (
        <ul className="mt-3 space-y-1">
          {results.map((r, i) => (
            <li
              key={i}
              className={`flex items-start gap-1.5 text-xs ${r.ok ? (r.warning ? "text-amber-700" : "text-green-700") : "text-red-600"}`}
            >
              {r.ok && !r.warning ? (
                <CheckCircle2 size={13} className="mt-0.5 shrink-0" />
              ) : (
                <AlertTriangle size={13} className="mt-0.5 shrink-0" />
              )}
              <span>
                <strong>{r.filename}</strong>:{" "}
                {r.ok ? r.warning || "uploaded and read. Your doctor will see it with your case." : r.error}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
