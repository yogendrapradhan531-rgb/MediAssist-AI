import { memo, useState, useEffect, useCallback, useMemo } from "react";
import { useNavigate, Link } from "react-router-dom";
import { ArrowRightLeft, LogOut, AlertTriangle, CheckCircle2, Sparkles, RefreshCw, FileText, KeyRound, Trash2, Settings, ExternalLink } from "lucide-react";
import { api, session } from "../lib/api";
import DietPlanView from "../components/DietPlanView";
import { useSpecialties } from "../lib/useSpecialties";

const STATUS_STYLES = {
  pending: "bg-amber-100 text-amber-800",
  draft_generated: "bg-blue-100 text-blue-800",
  approved: "bg-green-100 text-green-800",
  rejected: "bg-red-100 text-red-800",
};

const STATUS_LABELS = {
  pending: "Awaiting Draft",
  draft_generated: "Draft Ready",
  approved: "Approved",
  rejected: "Rejected",
};

export default function DoctorDashboard() {
  const [patients, setPatients] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [aiStatus, setAiStatus] = useState(null);
  const navigate = useNavigate();
  const doctorName = session.doctorName;
  const [me, setMe] = useState(null);
  const specialties = useSpecialties();

  const logout = useCallback(() => {
    session.clear();
    navigate("/doctor/login");
  }, [navigate]);

  // Any 401 means the token expired or the server restarted with a new secret.
  const handleError = useCallback(
    (err) => {
      if (err.status === 401) logout();
      else throw err;
    },
    [logout],
  );

  const load = useCallback(async () => {
    try {
      setPatients(await api.doctorListPatients());
      setError(null);
    } catch (err) {
      try {
        handleError(err);
      } catch (e) {
        setError(e.message);
      }
    } finally {
      setLoading(false);
    }
  }, [handleError]);

  useEffect(() => {
    if (!session.token) {
      navigate("/doctor/login");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const list = await api.doctorListPatients();
        if (!cancelled) {
          setPatients(list);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          if (err.status === 401) logout();
          else setError(err.message);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    api.aiStatus().then((res) => { if (!cancelled) setAiStatus(res); }).catch(() => { if (!cancelled) setAiStatus(null); });
    api.getMe().then((res) => { if (!cancelled) setMe(res); }).catch(() => { if (!cancelled) setMe(null); });
    return () => {
      cancelled = true;
    };
  }, [logout, navigate]);

  return (
    <div className="min-h-screen bg-slate-100 py-10 px-4">
      <div className="max-w-4xl mx-auto bg-white rounded-2xl shadow-lg p-8">
        <div className="flex flex-wrap justify-between items-center gap-3 mb-5">
          <h1 className="text-2xl font-bold text-blue-900">Doctor Dashboard</h1>
          <div className="flex items-center gap-3">
            <span className="text-sm text-slate-500">Signed in as {doctorName}</span>
            <span className="text-xs font-semibold bg-blue-50 text-blue-800 border border-blue-100 rounded-full px-2.5 py-1">
              {session.isAdmin ? "All departments" : me?.specialization || "General Medicine"}
            </span>
            {session.isAdmin && (
              <Link
                to="/doctor/admin"
                className="flex items-center gap-1 text-sm border border-slate-300 rounded-lg px-3 py-1.5 hover:bg-slate-50"
              >
                <Settings size={14} /> Admin
              </Link>
            )}
            <button
              onClick={logout}
              className="flex items-center gap-1 text-sm border border-slate-300 rounded-lg px-3 py-1.5 hover:bg-slate-50"
            >
              <LogOut size={14} /> Log out
            </button>
          </div>
        </div>

        <div className="bg-blue-50 border border-blue-100 rounded-lg text-sm text-slate-600 p-3 mb-6">
          Every AI-drafted suggestion below is screened by the rule engine before you see it. Nothing
          reaches the patient until you approve it here.
        </div>

        {me && !me.registration_number && <RegistrationPrompt onSaved={setMe} />}

        {aiStatus && (
          <p
            className={`text-xs rounded-lg px-3 py-2 mb-4 border ${
              aiStatus.ok ? "bg-green-50 border-green-100 text-green-800" : "bg-amber-50 border-amber-200 text-amber-900"
            }`}
          >
            <strong>AI drafts:</strong>{" "}
            {aiStatus.ok
              ? aiStatus.detail
              : `unavailable, so drafts cannot be generated right now. ${aiStatus.configured ? "Gemini error: " : ""}${aiStatus.detail}`}
          </p>
        )}

        {loading && <p className="text-sm text-slate-400">Loading patients&hellip;</p>}
        {error && <p className="text-sm text-red-600 mb-4">{error}</p>}
        {!loading && !error && patients.length === 0 && (
          <p className="text-sm text-slate-400">No patient submissions yet.</p>
        )}

        <div className="space-y-5">
          {patients.map((p) => (
            // Keyed by draft id too, so the edit fields re-initialise from a newly generated draft.
            <PatientCard
              key={`${p.id}:${p.latest_draft?.id ?? "none"}`}
              patient={p}
              specialties={specialties}
              onChanged={load}
              onError={handleError}
              isAdmin={session.isAdmin}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

const ReviewEditor = memo(function ReviewEditor({ draft, busy, onSubmit }) {
  const [notes, setNotes] = useState(draft.ai_diagnosis_notes || "");
  const [meds, setMeds] = useState(draft.ai_medication_suggestions || "");
  const [diet, setDiet] = useState(draft.ai_diet_suggestions || "");
  const nothingToApprove = ![notes, meds, diet].some((v) => v.trim());

  return (
    <div className="border-t border-dashed border-slate-200 mt-4 pt-4 space-y-3">
      <label className="block">
        <span className="block text-xs font-semibold text-slate-600 mb-1">Final Notes</span>
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} className="input text-sm" />
      </label>
      <label className="block">
        <span className="block text-xs font-semibold text-slate-600 mb-1">Final Medications</span>
        <input value={meds} onChange={(e) => setMeds(e.target.value)} className="input text-sm" />
      </label>
      <label className="block">
        <span className="block text-xs font-semibold text-slate-600 mb-1">
          Final Diet Plan <span className="font-normal text-slate-400">(edit freely; keep headings in CAPITALS and start items with •)</span>
        </span>
        <textarea value={diet} onChange={(e) => setDiet(e.target.value)} rows={12} className="input text-sm font-mono" />
      </label>
      <div className="flex gap-3">
        <button
          onClick={() => onSubmit("approved", { final_notes: notes, final_medications: meds, final_diet: diet })}
          disabled={busy !== null || nothingToApprove}
          title={nothingToApprove ? "Fill in at least one field before approving" : undefined}
          className="bg-green-700 hover:bg-green-800 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2 rounded-lg"
        >
          {busy === "approved" ? "Approving…" : "Approve"}
        </button>
        <button
          onClick={() => onSubmit("rejected", { final_notes: notes, final_medications: meds, final_diet: diet })}
          disabled={busy !== null}
          className="bg-red-700 hover:bg-red-800 disabled:opacity-50 text-white text-sm font-semibold px-4 py-2 rounded-lg"
        >
          {busy === "rejected" ? "Rejecting…" : "Reject"}
        </button>
      </div>
    </div>
  );
});

const PatientCard = memo(function PatientCard({ patient, specialties, onChanged, onError, isAdmin }) {
  const draft = patient.latest_draft;
  const [busy, setBusy] = useState(null); // "draft" | "approved" | "rejected" | null
  const [error, setError] = useState(null);
  const [labReports, setLabReports] = useState(null);
  const [newCode, setNewCode] = useState(null);
  const [transferOpen, setTransferOpen] = useState(false);
  const [toSpecialty, setToSpecialty] = useState("");
  const [reason, setReason] = useState("");

  const rawFlags = draft?.rule_engine_flags;
  const draftId = draft?.id;

  const flags = useMemo(() => {
    try {
      return JSON.parse(rawFlags || "[]");
    } catch {
      return [];
    }
  }, [rawFlags]);

  const sortedReports = useMemo(() => (labReports ? sortReports(labReports) : null), [labReports]);

  const availableSpecialties = useMemo(
    () => specialties.filter((s) => s !== (patient.specialty || "General Medicine")),
    [specialties, patient.specialty],
  );

  const run = useCallback(
    async (kind, action) => {
      setBusy(kind);
      setError(null);
      try {
        await action();
        await onChanged();
      } catch (err) {
        try {
          onError(err);
        } catch (e) {
          setError(e.message);
        }
      } finally {
        setBusy(null);
      }
    },
    [onChanged, onError],
  );

  const generateDraft = () => run("draft", () => api.generateDraft(patient.id));

  const transfer = () => run("transfer", () => api.transferPatient(patient.id, toSpecialty, reason.trim()));

  const submitReview = useCallback(
    (decision, fields) =>
      run(decision, () =>
        api.reviewDraft(draftId, {
          decision,
          ...fields,
        }),
      ),
    [draftId, run],
  );

  const toggleLabReports = async () => {
    if (labReports) {
      setLabReports(null);
      return;
    }
    try {
      setLabReports(await api.listLabReports(patient.id));
    } catch (err) {
      try {
        onError(err);
      } catch (e) {
        setError(e.message);
      }
    }
  };

  const resetCode = async () => {
    if (!window.confirm(`Issue a new access code for ${patient.full_name}? Their old code will stop working.`)) return;
    setError(null);
    try {
      setNewCode((await api.resetAccessCode(patient.id)).access_code);
    } catch (err) {
      try {
        onError(err);
      } catch (e) {
        setError(e.message);
      }
    }
  };

  const deletePatient = async () => {
    const typed = window.prompt(
      `This permanently deletes ALL data for ${patient.full_name} (Ref #${patient.id}): intake, lab reports, drafts and approvals.\n\nType DELETE to confirm.`,
    );
    if (typed !== "DELETE") return;
    run("delete", () => api.deletePatient(patient.id));
  };

  const viewFile = async (reportId) => {
    setError(null);
    try {
      await api.openLabFile(patient.id, reportId);
    } catch (err) {
      try {
        onError(err);
      } catch (e) {
        setError(e.message);
      }
    }
  };

  const reviewed = patient.status === "approved" || patient.status === "rejected";

  return (
    <div className="border border-slate-200 rounded-xl p-5">
      <div className="flex flex-wrap justify-between items-center gap-2 mb-2">
        <h3 className="font-semibold text-slate-800">
          {patient.full_name} ({patient.age}, {patient.gender}){" "}
          <span className="text-xs font-normal text-slate-500">Ref #{patient.id}</span>
        </h3>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={resetCode}
            title="Issue a new access code for a patient who lost theirs"
            className="flex items-center gap-1 text-xs font-semibold text-slate-700 border border-slate-300 rounded-lg px-2.5 py-1 hover:bg-slate-50"
          >
            <KeyRound size={13} /> New access code
          </button>
          {isAdmin && (
            <button
              onClick={deletePatient}
              disabled={busy !== null}
              title="Permanently delete this patient's data (e.g. on their request)"
              className="flex items-center gap-1 text-xs font-semibold text-red-700 border border-red-200 rounded-lg px-2.5 py-1 hover:bg-red-50 disabled:opacity-50"
            >
              <Trash2 size={13} /> Delete
            </button>
          )}
          <span className={`text-xs font-bold uppercase tracking-wide px-2.5 py-1 rounded-full ${STATUS_STYLES[patient.status] || ""}`}>
            {STATUS_LABELS[patient.status] || patient.status}
          </span>
        </div>
      </div>

      {newCode && (
        <p className="bg-amber-50 border border-amber-200 text-amber-900 text-sm rounded-lg px-3 py-2 mb-3">
          New access code for Ref #{patient.id}:{" "}
          <strong className="font-mono tracking-wider text-base">{newCode}</strong>. Confirm the patient&rsquo;s identity
          (name and phone number) before sharing it. It won&rsquo;t be shown again, and the old code no longer works.
        </p>
      )}

      <p className="text-xs text-slate-500 mb-2">
        <strong className="text-slate-700">{patient.specialty || "General Medicine"}</strong>
        {patient.routing_reason ? ` · ${patient.routing_reason}` : ""}
        {!reviewed && (
          <button
            onClick={() => setTransferOpen((o) => !o)}
            className="ml-2 inline-flex items-center gap-1 text-blue-800 font-semibold hover:underline"
          >
            <ArrowRightLeft size={12} /> Transfer
          </button>
        )}
      </p>

      {transferOpen && !reviewed && (
        <div className="flex flex-wrap items-center gap-2 bg-slate-50 border border-slate-200 rounded-lg p-3 mb-3 text-sm">
          <select value={toSpecialty} onChange={(e) => setToSpecialty(e.target.value)} className="input max-w-[12rem]">
            <option value="">Move to&hellip;</option>
            {availableSpecialties.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={120}
            placeholder="Reason (e.g. pain is cardiac in origin)"
            className="input flex-1 min-w-[12rem]"
          />
          <button
            onClick={transfer}
            disabled={busy !== null || !toSpecialty || reason.trim().length < 3}
            className="bg-blue-900 hover:bg-blue-950 disabled:opacity-60 text-white font-semibold px-3 py-2 rounded-lg"
          >
            {busy === "transfer" ? "Moving…" : "Transfer case"}
          </button>
        </div>
      )}

      <div className="text-sm text-slate-600 space-y-0.5 mb-3">
        <LongText label="Symptoms" text={patient.symptoms} />
        <LongText label="History" text={patient.medical_history || "None reported"} />
        <LongText label="Current Medications" text={patient.current_medications || "None reported"} />
        <p><strong>Contact:</strong> {patient.contact_number}</p>
        {patient.lab_report_count > 0 && (
          <button onClick={toggleLabReports} className="flex items-center gap-1 text-blue-800 text-xs font-semibold hover:underline mt-1">
            <FileText size={12} />
            {labReports ? "Hide" : "Show"} lab report text ({patient.lab_report_count})
          </button>
        )}
      </div>

      {sortedReports && (
        <div className="mb-3 space-y-2">
          {sortedReports.map((r) => (
            <div key={r.id} className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs">
              <p className="flex flex-wrap items-center gap-2 font-semibold text-slate-700 mb-1">
                <span className="break-all">{r.original_filename}</span>
                <span
                  className={`uppercase tracking-wide text-[10px] font-bold px-1.5 py-0.5 rounded ${
                    r.report_type === "previous" ? "bg-slate-200 text-slate-600" : "bg-blue-100 text-blue-800"
                  }`}
                >
                  {r.report_type}
                </span>
                <span className="font-normal text-slate-500">
                  {r.report_date ? `dated ${formatDate(r.report_date)}` : "no report date given"}
                </span>
                {r.has_file && (
                  <button
                    onClick={() => viewFile(r.id)}
                    className="ml-auto flex items-center gap-1 font-semibold text-blue-800 hover:underline"
                  >
                    <ExternalLink size={12} /> View original
                  </button>
                )}
              </p>
              <pre className="whitespace-pre-wrap font-mono text-slate-600">{r.ocr_text || "(no text extracted)"}</pre>
            </div>
          ))}
        </div>
      )}

      {patient.status === "draft_generated" && patient.has_new_lab_reports && (
        <p className="flex items-start gap-1.5 bg-amber-50 border border-amber-200 text-amber-900 text-xs rounded-lg px-3 py-2 mb-3">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" />
          New lab report(s) were uploaded after this draft was made. Regenerate the draft to include them.
        </p>
      )}

      {!reviewed && (
        <button
          onClick={generateDraft}
          disabled={busy !== null}
          className={`flex items-center gap-1.5 text-sm font-semibold px-4 py-2 rounded-lg disabled:opacity-60 ${
            draft
              ? "border border-slate-300 text-slate-700 hover:bg-slate-50 mb-3"
              : "bg-blue-900 hover:bg-blue-950 text-white"
          }`}
        >
          {draft ? <RefreshCw size={14} /> : <Sparkles size={14} />}
          {busy === "draft" ? "Generating…" : draft ? "Regenerate AI Draft" : "Generate AI Draft"}
        </button>
      )}

      {draft && patient.status !== "pending" && (
        <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-sm space-y-3">
          <div>
            <span className="block font-semibold text-blue-900 text-xs mb-0.5">
              AI Diagnosis Notes (source: {draft.source})
            </span>
            {draft.ai_diagnosis_notes}
          </div>
          <div>
            <span className="block font-semibold text-blue-900 text-xs mb-0.5">AI Medication Suggestions</span>
            {draft.ai_medication_suggestions}
          </div>
          <div>
            <span className="block font-semibold text-blue-900 text-xs mb-1">AI Diet Plan</span>
            <DietPlanView text={draft.ai_diet_suggestions} />
          </div>
          <div>
            <span className="block font-semibold text-blue-900 text-xs mb-1">Rule Engine Screening</span>
            {flags.length === 0 ? (
              <p className="flex items-center gap-1.5 text-green-700 text-xs">
                <CheckCircle2 size={14} /> No conflicts flagged by the rule engine
              </p>
            ) : (
              flags.map((f, i) => (
                <p key={i} className="flex items-start gap-1.5 bg-red-50 border-l-4 border-red-500 text-red-800 text-xs px-2.5 py-1.5 rounded mb-1">
                  <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {f}
                </p>
              ))
            )}
          </div>
        </div>
      )}

      {patient.status === "draft_generated" && draft && (
        <ReviewEditor draft={draft} busy={busy} onSubmit={submitReview} />
      )}

      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

      {reviewed && (
        <p
          className={`mt-3 border text-xs rounded-lg px-3 py-2 ${
            patient.status === "approved"
              ? "bg-green-50 border-green-100 text-green-800"
              : "bg-red-50 border-red-100 text-red-800"
          }`}
        >
          This case has already been {patient.status}. The patient can see the outcome with their reference number and
          access code.
        </p>
      )}
    </div>
  );
});

// Oldest first, so previous reports read before current ones.
function sortReports(reports) {
  const day = (r) => r.report_date || r.uploaded_at.slice(0, 10);
  return [...reports].sort((a, b) => day(a).localeCompare(day(b)) || a.id - b.id);
}

function formatDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString();
}

// Long patient text is cut to ~3 lines with a "Show more" toggle so cards stay readable.
function LongText({ label, text }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 280;
  return (
    <p>
      <strong>{label}:</strong> {long && !open ? `${text.slice(0, 280).trimEnd()}…` : text}
      {long && (
        <button onClick={() => setOpen(!open)} className="ml-1 text-blue-800 text-xs font-semibold hover:underline">
          {open ? "Show less" : "Show more"}
        </button>
      )}
    </p>
  );
}

// Asks the doctor once for their medical council registration number; it is shown to patients
// with every approved result (and can be made mandatory with REQUIRE_REGISTRATION_NUMBER=1).
function RegistrationPrompt({ onSaved }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState(null);
  const save = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      onSaved(await api.updateMe({ registration_number: value }));
    } catch (err) {
      setError(err.message);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-wrap items-center gap-2 bg-amber-50 border border-amber-200 text-amber-900 text-xs rounded-lg px-3 py-2 mb-4">
      <span>
        <strong>Add your medical registration number</strong> (NMC / State Medical Council) — it is shown to patients on
        approved advice.
      </span>
      <input
        required
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="e.g. KMC 12345"
        className="input text-xs py-1 w-40"
      />
      <button type="submit" className="bg-amber-700 hover:bg-amber-800 text-white font-semibold px-3 py-1 rounded">
        Save
      </button>
      {error && <span className="text-red-700">{error}</span>}
    </form>
  );
}
