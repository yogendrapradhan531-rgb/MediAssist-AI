import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { LogOut, AlertTriangle, CheckCircle2, Sparkles } from "lucide-react";
import { api } from "../lib/api";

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
  const navigate = useNavigate();
  const doctorName = localStorage.getItem("mediassist_doctor_name");

  const load = useCallback(async () => {
    try {
      const data = await api.doctorListPatients();
      setPatients(data);
    } catch (err) {
      if (err.status === 401) {
        localStorage.removeItem("mediassist_token");
        navigate("/doctor/login");
      }
    } finally {
      setLoading(false);
    }
  }, [navigate]);

  useEffect(() => {
    load();
  }, [load]);

  const logout = () => {
    localStorage.removeItem("mediassist_token");
    localStorage.removeItem("mediassist_doctor_name");
    navigate("/doctor/login");
  };

  const generateDraft = async (patientId) => {
    await api.generateDraft(patientId);
    load();
  };

  return (
    <div className="min-h-screen bg-slate-100 py-10 px-4">
      <div className="max-w-4xl mx-auto bg-white rounded-2xl shadow-lg p-8">
        <div className="flex flex-wrap justify-between items-center gap-3 mb-5">
          <h1 className="text-2xl font-bold text-blue-900">Doctor Dashboard</h1>
          <div className="flex items-center gap-3">
            <span className="text-sm text-slate-500">Signed in as {doctorName}</span>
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

        {loading && <p className="text-sm text-slate-400">Loading patients&hellip;</p>}
        {!loading && patients.length === 0 && (
          <p className="text-sm text-slate-400">No patient submissions yet.</p>
        )}

        <div className="space-y-5">
          {patients.map((p) => (
            <PatientCard key={p.id} patient={p} onGenerateDraft={generateDraft} onReviewed={load} />
          ))}
        </div>
      </div>
    </div>
  );
}

function PatientCard({ patient, onGenerateDraft, onReviewed }) {
  const draft = patient.latest_draft;
  const [notes, setNotes] = useState(draft?.ai_diagnosis_notes || "");
  const [meds, setMeds] = useState(draft?.ai_medication_suggestions || "");
  const [diet, setDiet] = useState(draft?.ai_diet_suggestions || "");

  let flags = [];
  try {
    flags = JSON.parse(draft?.rule_engine_flags || "[]");
  } catch (e) {
    flags = [];
  }

  const submitReview = async (decision) => {
    await api.reviewDraft(draft.id, {
      decision,
      final_notes: notes,
      final_medications: meds,
      final_diet: diet,
    });
    onReviewed();
  };

  return (
    <div className="border border-slate-200 rounded-xl p-5">
      <div className="flex justify-between items-center mb-2">
        <h3 className="font-semibold text-slate-800">
          {patient.full_name} ({patient.age}, {patient.gender})
        </h3>
        <span className={`text-xs font-bold uppercase tracking-wide px-2.5 py-1 rounded-full ${STATUS_STYLES[patient.status]}`}>
          {STATUS_LABELS[patient.status]}
        </span>
      </div>

      <div className="text-sm text-slate-600 space-y-0.5 mb-3">
        <p><strong>Symptoms:</strong> {patient.symptoms}</p>
        <p><strong>History:</strong> {patient.medical_history || "None reported"}</p>
        <p><strong>Current Medications:</strong> {patient.current_medications || "None reported"}</p>
      </div>

      {patient.status === "pending" && (
        <button
          onClick={() => onGenerateDraft(patient.id)}
          className="flex items-center gap-1.5 bg-blue-900 hover:bg-blue-950 text-white text-sm font-semibold px-4 py-2 rounded-lg"
        >
          <Sparkles size={14} /> Generate AI Draft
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
            <span className="block font-semibold text-blue-900 text-xs mb-0.5">AI Diet Suggestions</span>
            {draft.ai_diet_suggestions}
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

      {patient.status === "draft_generated" && (
        <div className="border-t border-dashed border-slate-200 mt-4 pt-4 space-y-3">
          <label className="block">
            <span className="block text-xs font-semibold text-slate-600 mb-1">Final Notes</span>
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} className="input text-sm" />
          </label>
          <label className="block">
            <span className="block text-xs font-semibold text-slate-600 mb-1">Final Medications</span>
            <input value={meds} onChange={(e) => setMeds(e.target.value)} className="input text-sm" />
          </label>
          <label className="block">
            <span className="block text-xs font-semibold text-slate-600 mb-1">Final Diet</span>
            <input value={diet} onChange={(e) => setDiet(e.target.value)} className="input text-sm" />
          </label>
          <div className="flex gap-3">
            <button
              onClick={() => submitReview("approved")}
              className="bg-green-700 hover:bg-green-800 text-white text-sm font-semibold px-4 py-2 rounded-lg"
            >
              Approve
            </button>
            <button
              onClick={() => submitReview("rejected")}
              className="bg-red-700 hover:bg-red-800 text-white text-sm font-semibold px-4 py-2 rounded-lg"
            >
              Reject
            </button>
          </div>
        </div>
      )}

      {(patient.status === "approved" || patient.status === "rejected") && (
        <p className="mt-3 bg-green-50 border border-green-100 text-green-800 text-xs rounded-lg px-3 py-2">
          This case has already been {patient.status}.
        </p>
      )}
    </div>
  );
}
