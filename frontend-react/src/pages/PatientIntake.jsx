import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { Stethoscope, Upload } from "lucide-react";
import { api } from "../lib/api";

export default function PatientIntake() {
  const [form, setForm] = useState({
    full_name: "",
    age: "",
    gender: "",
    contact_number: "",
    symptoms: "",
    medical_history: "",
    current_medications: "",
  });
  const [status, setStatus] = useState(null); // { type: 'success'|'error', text }
  const [patients, setPatients] = useState([]);
  const [lastPatientId, setLastPatientId] = useState(null);
  const [labFile, setLabFile] = useState(null);
  const [labStatus, setLabStatus] = useState(null);

  const loadPatients = () => {
    api.listPatients().then(setPatients).catch(() => {});
  };

  useEffect(() => {
    loadPatients();
  }, []);

  const update = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setStatus(null);
    try {
      const payload = { ...form, age: parseInt(form.age, 10) };
      const created = await api.createPatient(payload);
      setStatus({ type: "success", text: "Intake submitted successfully." });
      setLastPatientId(created.id);
      setForm({
        full_name: "",
        age: "",
        gender: "",
        contact_number: "",
        symptoms: "",
        medical_history: "",
        current_medications: "",
      });
      loadPatients();
    } catch (err) {
      setStatus({ type: "error", text: err.message });
    }
  };

  const uploadLab = async () => {
    if (!labFile || !lastPatientId) return;
    setLabStatus(null);
    try {
      await api.uploadLabReport(lastPatientId, labFile);
      setLabStatus({ type: "success", text: "Lab report uploaded and OCR-processed." });
    } catch (err) {
      setLabStatus({ type: "error", text: err.message });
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

          <button
            type="submit"
            className="w-full bg-blue-900 hover:bg-blue-950 text-white font-semibold py-3 rounded-lg transition"
          >
            Submit Intake
          </button>
        </form>

        {status && (
          <p className={`mt-3 text-sm ${status.type === "success" ? "text-green-700" : "text-red-600"}`}>
            {status.text}
          </p>
        )}

        {lastPatientId && (
          <div className="mt-5 border border-dashed border-slate-300 rounded-lg p-4">
            <p className="text-sm font-semibold text-slate-700 mb-2 flex items-center gap-1">
              <Upload size={14} /> Optional: attach a lab report (Phase 4 / OCR)
            </p>
            <input
              type="file"
              accept=".png,.jpg,.jpeg,.pdf"
              onChange={(e) => setLabFile(e.target.files[0])}
              className="text-xs mb-2"
            />
            <button
              onClick={uploadLab}
              type="button"
              className="block text-xs bg-slate-700 hover:bg-slate-800 text-white px-3 py-1.5 rounded"
            >
              Upload & Extract Text
            </button>
            {labStatus && (
              <p className={`mt-2 text-xs ${labStatus.type === "success" ? "text-green-700" : "text-red-600"}`}>
                {labStatus.text}
              </p>
            )}
          </div>
        )}

        <h2 className="text-blue-900 font-semibold mt-8 mb-2 text-sm">Recent Submissions</h2>
        <div className="space-y-2">
          {patients.slice(0, 5).map((p) => (
            <div key={p.id} className="border border-slate-200 rounded-lg px-3 py-2 text-sm">
              <span className="font-semibold text-blue-900">{p.full_name}</span>{" "}
              <span className="text-slate-500">
                ({p.age}, {p.gender}) &mdash; {p.status}
              </span>
              <div className="text-slate-600 text-xs mt-0.5">Symptoms: {p.symptoms}</div>
            </div>
          ))}
          {patients.length === 0 && <p className="text-xs text-slate-400">No submissions yet.</p>}
        </div>

        <div className="text-center mt-6">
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
