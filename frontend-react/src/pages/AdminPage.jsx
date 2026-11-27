import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, UserPlus, ScrollText } from "lucide-react";
import { api, session } from "../lib/api";
import { useSpecialties } from "../lib/useSpecialties";

const ACTION_LABELS = {
  "patient.created": "Patient submitted intake (consent given)",
  "lab_reports.uploaded": "Lab reports uploaded",
  "lab_reports.viewed": "Lab report text viewed",
  "lab_report.file_viewed": "Original lab report file opened",
  "portal.viewed": "Patient viewed result page",
  "portal.access_denied": "Wrong access code entered",
  "patients.list_viewed": "Patient list viewed",
  "draft.generated": "AI draft generated",
  "draft.approved": "Draft approved",
  "draft.rejected": "Draft rejected",
  "access_code.reset": "Access code reissued",
  "patient.deleted": "Patient data deleted",
  "patient.transferred": "Case transferred to another specialty",
  "auth.login": "Logged in",
  "auth.login_failed": "Failed login",
  "doctor.profile_updated": "Profile updated",
  "admin.doctor_created": "Doctor account created",
  "admin.doctor_activated": "Doctor account activated",
  "admin.doctor_deactivated": "Doctor account deactivated",
};

export default function AdminPage() {
  const navigate = useNavigate();
  const [doctors, setDoctors] = useState([]);
  const [log, setLog] = useState([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState(null);
  const [togglingId, setTogglingId] = useState(null);

  const fail = useCallback(
    (err) => {
      if (err.status === 401) {
        session.clear();
        navigate("/doctor/login");
      } else setError(err.message);
    },
    [navigate],
  );

  const loadDoctors = useCallback(() => api.listDoctors().then(setDoctors).catch(fail), [fail]);
  const loadLog = useCallback((pid) => api.auditLog(pid).then(setLog).catch(fail), [fail]);

  useEffect(() => {
    if (!session.token) {
      navigate("/doctor/login");
      return;
    }
    let cancelled = false;
    api.listDoctors().then((res) => { if (!cancelled) setDoctors(res); }).catch((err) => { if (!cancelled) fail(err); });
    api.auditLog("").then((res) => { if (!cancelled) setLog(res); }).catch((err) => { if (!cancelled) fail(err); });
    return () => {
      cancelled = true;
    };
  }, [navigate, fail]);

  const toggle = async (d) => {
    setError(null);
    setTogglingId(d.id);
    try {
      await api.setDoctorActive(d.id, !d.is_active);
      loadDoctors();
    } catch (err) {
      fail(err);
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 py-10 px-4">
      <div className="max-w-5xl mx-auto bg-white rounded-2xl shadow-lg p-8 space-y-8">
        <div className="flex flex-wrap justify-between items-center gap-3">
          <h1 className="text-2xl font-bold text-blue-900">Admin</h1>
          <Link to="/doctor/dashboard" className="flex items-center gap-1 text-sm text-blue-800 font-semibold hover:underline">
            <ArrowLeft size={14} /> Back to dashboard
          </Link>
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}

        <section>
          <h2 className="font-semibold text-blue-900 mb-3">Doctor accounts</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm border border-slate-200">
              <thead className="bg-slate-50 text-left text-xs text-slate-600">
                <tr>
                  <th className="p-2">Name</th>
                  <th className="p-2">Email</th>
                  <th className="p-2">Specialty</th>
                  <th className="p-2">Reg. No.</th>
                  <th className="p-2">Role</th>
                  <th className="p-2">Status</th>
                  <th className="p-2"></th>
                </tr>
              </thead>
              <tbody>
                {doctors.map((d) => (
                  <tr key={d.id} className="border-t border-slate-200">
                    <td className="p-2">{d.name}</td>
                    <td className="p-2 break-all">{d.email}</td>
                    <td className="p-2">{d.specialization || <span className="text-slate-400">General Medicine</span>}</td>
                    <td className="p-2">{d.registration_number || <span className="text-amber-700">missing</span>}</td>
                    <td className="p-2 capitalize">{d.role}</td>
                    <td className="p-2">{d.is_active ? "Active" : <span className="text-red-700">Deactivated</span>}</td>
                    <td className="p-2 text-right">
                      <button
                        onClick={() => toggle(d)}
                        disabled={togglingId === d.id}
                        className="text-xs font-semibold text-blue-800 hover:underline disabled:opacity-50"
                      >
                        {togglingId === d.id ? "Saving…" : d.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <NewDoctorForm onCreated={loadDoctors} onError={fail} />
        </section>

        <section>
          <h2 className="font-semibold text-blue-900 mb-1 flex items-center gap-1.5">
            <ScrollText size={16} /> Audit log
          </h2>
          <p className="text-xs text-slate-500 mb-3">
            Who did what, and when. Medical details and contact information are never written to this log.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              loadLog(filter.trim());
            }}
            className="flex gap-2 mb-3"
          >
            <input
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter by patient reference no."
              inputMode="numeric"
              className="input text-sm max-w-xs"
            />
            <button className="text-sm border border-slate-300 rounded-lg px-3 hover:bg-slate-50">Filter</button>
          </form>
          <div className="overflow-x-auto max-h-[28rem] overflow-y-auto border border-slate-200 rounded">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 text-left text-slate-600 sticky top-0">
                <tr>
                  <th className="p-2">When</th>
                  <th className="p-2">Who</th>
                  <th className="p-2">Action</th>
                  <th className="p-2">Patient</th>
                  <th className="p-2">Detail</th>
                  <th className="p-2">IP</th>
                </tr>
              </thead>
              <tbody>
                {log.map((e) => (
                  <tr key={e.id} className="border-t border-slate-100">
                    <td className="p-2 whitespace-nowrap">{new Date(e.at).toLocaleString()}</td>
                    <td className="p-2">
                      {e.actor_type === "doctor" ? `Doctor #${e.actor_id}` : e.actor_type === "patient" ? "Patient" : "Anonymous"}
                    </td>
                    <td className="p-2">{ACTION_LABELS[e.action] || e.action}</td>
                    <td className="p-2">{e.patient_id ? `#${e.patient_id}` : ""}</td>
                    <td className="p-2 text-slate-500">{e.detail}</td>
                    <td className="p-2 text-slate-400">{e.ip}</td>
                  </tr>
                ))}
                {log.length === 0 && (
                  <tr>
                    <td colSpan={6} className="p-3 text-slate-400">
                      No entries.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}

function NewDoctorForm({ onCreated, onError }) {
  const specialties = useSpecialties();
  const empty = { name: "", email: "", password: "", specialization: "", registration_number: "", role: "doctor" };
  const [form, setForm] = useState(empty);
  const [message, setMessage] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const update = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setMessage(null);
    setSubmitting(true);
    try {
      const d = await api.createDoctor(form);
      setMessage(`Created ${d.name}. Share the password with them securely.`);
      setForm(empty);
      onCreated();
    } catch (err) {
      onError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-2 text-sm border border-dashed border-slate-300 rounded-lg p-4">
      <p className="sm:col-span-3 font-semibold text-slate-700 flex items-center gap-1.5">
        <UserPlus size={15} /> Add a doctor
      </p>
      <input required value={form.name} onChange={update("name")} placeholder="Full name" className="input" />
      <input required type="email" value={form.email} onChange={update("email")} placeholder="Email" className="input" />
      <input
        required
        type="password"
        minLength={8}
        value={form.password}
        onChange={update("password")}
        placeholder="Temporary password (8+)"
        autoComplete="new-password"
        className="input"
      />
      <input value={form.registration_number} onChange={update("registration_number")} placeholder="Registration no." className="input" />
      <select value={form.specialization} onChange={update("specialization")} className="input">
        <option value="">Specialty (blank = General Medicine)</option>
        {specialties.map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </select>
      <select value={form.role} onChange={update("role")} className="input">
        <option value="doctor">Doctor</option>
        <option value="admin">Admin</option>
      </select>
      <button
        type="submit"
        disabled={submitting}
        className="sm:col-span-3 bg-blue-900 hover:bg-blue-950 disabled:opacity-60 text-white font-semibold py-2 rounded-lg"
      >
        {submitting ? "Creating…" : "Create account"}
      </button>
      {message && <p className="sm:col-span-3 text-green-700">{message}</p>}
    </form>
  );
}
