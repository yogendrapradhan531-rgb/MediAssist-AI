import { useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardCheck, Clock, UserRound, CheckCircle2, AlertCircle, FileText } from "lucide-react";
import { api } from "../lib/api";
import LabReportUploader from "../components/LabReportUploader";
import DietPlanView from "../components/DietPlanView";

export default function PatientStatus() {
  const [patientId, setPatientId] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  // The id + code that last worked, so uploads/refreshes don't depend on the inputs being edited.
  const [verified, setVerified] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setResult(null);
    setVerified(null);
    setLoading(true);
    try {
      setResult(await api.checkStatus(patientId, accessCode));
      setVerified({ patientId: Number(patientId), accessCode });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const refresh = async () => {
    if (!verified) return;
    try {
      setResult(await api.checkStatus(verified.patientId, verified.accessCode));
    } catch {
      /* keep showing the previous result */
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 flex justify-center py-10 px-4">
      <div className="w-full max-w-lg bg-white rounded-2xl shadow-lg p-8">
        <div className="flex items-center gap-2 mb-1">
          <ClipboardCheck className="text-blue-800" size={26} />
          <h1 className="text-2xl font-bold text-blue-900">MediAssist AI</h1>
        </div>
        <p className="text-slate-500 text-sm mb-6">Check My Result</p>

        <form onSubmit={submit} className="space-y-4">
          <label className="block">
            <span className="block text-sm font-semibold text-slate-700 mb-1">Reference number</span>
            <input
              required
              type="number"
              min="1"
              value={patientId}
              onChange={(e) => setPatientId(e.target.value)}
              className="input"
            />
          </label>
          <label className="block">
            <span className="block text-sm font-semibold text-slate-700 mb-1">Access code</span>
            <input
              required
              value={accessCode}
              onChange={(e) => setAccessCode(e.target.value)}
              placeholder="XXXX-XXXX"
              autoComplete="off"
              className="input font-mono uppercase tracking-wider"
            />
          </label>
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-blue-900 hover:bg-blue-950 disabled:opacity-60 text-white font-semibold py-2.5 rounded-lg transition"
          >
            {loading ? "Checking…" : "Check Result"}
          </button>
        </form>

        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

        {result && <ResultCard result={result} />}

        {result && <LabReportsSection result={result} verified={verified} onUploaded={refresh} />}

        <div className="text-center mt-6">
          <Link to="/" className="text-blue-800 text-xs font-semibold hover:underline">
            &larr; Back to Patient Intake
          </Link>
        </div>
      </div>
    </div>
  );
}

function ResultCard({ result }) {
  const reviewed = result.status === "approved" || result.status === "rejected";
  const tone =
    result.status === "approved"
      ? "bg-green-50 border-green-200 text-green-900"
      : result.status === "rejected"
        ? "bg-amber-50 border-amber-200 text-amber-900"
        : "bg-blue-50 border-blue-100 text-blue-900";
  const Icon = result.status === "approved" ? CheckCircle2 : reviewed ? AlertCircle : Clock;

  return (
    <div className="mt-6 space-y-4">
      <div className={`border rounded-lg p-4 text-sm ${tone}`}>
        <p className="font-semibold flex items-center gap-1.5 mb-1">
          <Icon size={16} /> {result.full_name}
        </p>
        <p>{result.message}</p>
        {reviewed && result.doctor_name && (
          <p className="text-xs mt-2 flex items-center gap-1 opacity-80">
            <UserRound size={12} /> Reviewed by {result.doctor_name}
            {result.doctor_registration_number && ` (Reg. No. ${result.doctor_registration_number})`}
            {result.decided_at && ` on ${new Date(result.decided_at).toLocaleDateString()}`}
          </p>
        )}
      </div>

      {result.status === "approved" && (
        <div className="border border-slate-200 rounded-lg p-4 text-sm space-y-3">
          <Section title="Doctor's notes" text={result.final_notes} />
          <Section title="Medications" text={result.final_medications} />
          {result.final_diet && result.final_diet.trim() && (
            <div>
              <span className="block font-semibold text-blue-900 text-xs mb-1">Your diet plan</span>
              <div className="text-slate-700">
                <DietPlanView text={result.final_diet} />
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Section({ title, text }) {
  if (!text || !text.trim()) return null;
  return (
    <div>
      <span className="block font-semibold text-blue-900 text-xs mb-0.5">{title}</span>
      <p className="text-slate-700 whitespace-pre-line">{text}</p>
    </div>
  );
}

function LabReportsSection({ result, verified, onUploaded }) {
  const reports = result.lab_reports || [];
  return (
    <div className="mt-6 space-y-3">
      <h2 className="text-sm font-semibold text-blue-900 flex items-center gap-1.5">
        <FileText size={15} /> Your lab reports
      </h2>
      {reports.length === 0 ? (
        <p className="text-xs text-slate-500">No lab reports uploaded yet.</p>
      ) : (
        <ul className="text-xs space-y-1">
          {reports.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 border border-slate-200 rounded-lg px-3 py-2">
              <span className="font-medium text-slate-700 break-all">{r.original_filename}</span>
              <span
                className={`uppercase tracking-wide font-bold px-1.5 py-0.5 rounded ${
                  r.report_type === "previous" ? "bg-slate-100 text-slate-600" : "bg-blue-100 text-blue-800"
                }`}
              >
                {r.report_type}
              </span>
              <span className="text-slate-500">
                {r.report_date ? `dated ${formatDate(r.report_date)}` : "no date given"}
              </span>
            </li>
          ))}
        </ul>
      )}
      {result.can_upload_lab_reports && verified ? (
        <LabReportUploader patientId={verified.patientId} accessCode={verified.accessCode} onUploaded={onUploaded} />
      ) : (
        result.status !== "pending" &&
        result.status !== "draft_generated" && (
          <p className="text-xs text-slate-500">Your case has been reviewed, so new reports can&rsquo;t be added here.</p>
        )
      )}
    </div>
  );
}

// "2026-03-02" -> local date string without timezone shifting
function formatDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString();
}
