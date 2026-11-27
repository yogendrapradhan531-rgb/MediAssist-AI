import { useState } from "react";
import { Link } from "react-router-dom";
import { Stethoscope, KeyRound } from "lucide-react";
import { api } from "../lib/api";
import LabReportUploader from "../components/LabReportUploader";
import { useSpecialties } from "../lib/useSpecialties";

export default function PatientIntake() {
  const specialties = useSpecialties();
  const [form, setForm] = useState({
    full_name: "",
    age: "",
    gender: "",
    contact_number: "",
    symptoms: "",
    specialty: "",
    medical_history: "",
    current_medications: "",
  });
  const [status, setStatus] = useState(null); // { type: 'success'|'error', text }
  const [submitting, setSubmitting] = useState(false);
  const [consent, setConsent] = useState(false);
  // { id, full_name, access_code } for the submission just made (never other patients' data)
  const [submitted, setSubmitted] = useState(null);

  const update = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setStatus(null);
    setSubmitting(true);
    try {
      const payload = { ...form, age: parseInt(form.age, 10), consent };
      const created = await api.createPatient(payload);
      setStatus({ type: "success", text: "Intake submitted successfully." });
      setSubmitted(created);
      setConsent(false);
      setForm({
        full_name: "",
        age: "",
        gender: "",
        contact_number: "",
        symptoms: "",
        specialty: "",
        medical_history: "",
        current_medications: "",
      });
    } catch (err) {
      setStatus({ type: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 flex justify-center py-10 px-4">
      <div className="w-full max-w-lg bg-white rounded-2xl shadow-lg p-8">
        <div className="flex items-center gap-2 mb-1">
          <Stethoscope className="text-blue-800" size={28} />
          <h1 className="text-2xl font-bold text-blue-900">MediAssist AI</h1>
        </div>
        <p className="text-slate-500 text-sm mb-6">Patient Intake Form</p>

        <form onSubmit={submit} className="space-y-4">
          <Field label="Full Name">
            <input
              required
              value={form.full_name}
              onChange={update("full_name")}
              className="input"
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Age">
              <input
                required
                type="number"
                min="0"
                max="120"
                value={form.age}
                onChange={update("age")}
                className="input"
              />
            </Field>
            <Field label="Gender">
              <select required value={form.gender} onChange={update("gender")} className="input">
                <option value="">Select</option>
                <option>Male</option>
                <option>Female</option>
                <option>Other</option>
              </select>
            </Field>
          </div>

          <Field label="Contact Number">
            <input
              required
              type="tel"
              value={form.contact_number}
              onChange={update("contact_number")}
              className="input"
            />
          </Field>

          <Field label="Symptoms">
            <textarea
              required
              rows={3}
              value={form.symptoms}
              onChange={update("symptoms")}
              placeholder="Describe what you're experiencing..."
              className="input"
            />
          </Field>

          <Field label="Department (optional)">
            <select value={form.specialty} onChange={update("specialty")} className="input">
              <option value="">Not sure &ndash; route my case automatically</option>
              {specialties.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Medical History (optional)">
            <textarea
              rows={2}
              value={form.medical_history}
              onChange={update("medical_history")}
              placeholder="Past conditions, surgeries, allergies..."
              className="input"
            />
          </Field>

          <Field label="Current Medications (optional)">
            <textarea
              rows={2}
              value={form.current_medications}
              onChange={update("current_medications")}
              placeholder="Any medicines you're currently taking..."
              className="input"
            />
          </Field>

          <label className="flex items-start gap-2 text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3">
            <input
              type="checkbox"
              required
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-1"
            />
            <span>
              I have read the{" "}
              <Link to="/privacy" target="_blank" className="text-blue-800 font-semibold underline">
                privacy notice
              </Link>{" "}
              and agree that my information and lab reports are used to prepare a draft for a doctor, including
              processing by an AI service with my name and contact details removed.
            </span>
          </label>

          <button
            type="submit"
            disabled={submitting || !consent}
            className="w-full bg-blue-900 hover:bg-blue-950 disabled:opacity-60 text-white font-semibold py-3 rounded-lg transition"
          >
            {submitting ? "Submitting…" : "Submit Intake"}
          </button>
        </form>

        {status && (
          <p className={`mt-3 text-sm ${status.type === "success" ? "text-green-700" : "text-red-600"}`}>
            {status.text}
          </p>
        )}

        {submitted && (
          <div className="mt-5 bg-amber-50 border border-amber-200 rounded-lg p-4 text-sm">
            <p className="font-semibold text-amber-900 flex items-center gap-1.5 mb-2">
              <KeyRound size={15} /> Save these details to check your result
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-slate-700">
              <dt>Reference number</dt>
              <dd className="font-mono font-bold text-slate-900">{submitted.id}</dd>
              <dt>Sent to</dt>
              <dd className="font-semibold text-slate-900" title={submitted.routing_reason}>
                {submitted.specialty} doctors
              </dd>
              <dt>Access code</dt>
              <dd className="font-mono font-bold text-slate-900 tracking-wider">{submitted.access_code}</dd>
            </dl>
            <p className="text-xs text-amber-800 mt-2">
              The access code is shown only once. Use both on the{" "}
              <Link to="/status" className="font-semibold underline">
                Check My Result
              </Link>{" "}
              page to add more lab reports or see the doctor&rsquo;s advice once your case is reviewed.
            </p>
          </div>
        )}

        {submitted && (
          <div className="mt-5">
            {/* keyed by patient so a new submission starts with an empty uploader */}
            <LabReportUploader key={submitted.id} patientId={submitted.id} accessCode={submitted.access_code} />
            <p className="text-xs text-slate-500 mt-2">
              Don&rsquo;t have them now? You can add reports later from the Check My Result page, until the doctor
              has reviewed your case.
            </p>
          </div>
        )}

        <div className="flex justify-between mt-8">
          <Link to="/status" className="text-blue-800 text-xs font-semibold hover:underline">
            Check My Result &rarr;
          </Link>
          <Link to="/doctor/login" className="text-blue-800 text-xs font-semibold hover:underline">
            Doctor Portal &rarr;
          </Link>
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="block text-sm font-semibold text-slate-700 mb-1">{label}</span>
      {children}
    </label>
  );
}
