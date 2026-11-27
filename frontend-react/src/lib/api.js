// Backend URL comes from VITE_API_BASE (see .env.example); falls back to local dev.
export const API_BASE = (import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000").replace(/\/+$/, "");

// The doctor's token lives in sessionStorage so it is cleared when the tab/browser closes.
const TOKEN_KEY = "mediassist_token";
const NAME_KEY = "mediassist_doctor_name";
const ROLE_KEY = "mediassist_role";

// Bump together with CONSENT_VERSION in backend/schemas.py when the privacy notice changes.
export const CONSENT_VERSION = "2026-10";

export const session = {
  get token() {
    return sessionStorage.getItem(TOKEN_KEY);
  },
  get doctorName() {
    return sessionStorage.getItem(NAME_KEY);
  },
  get role() {
    return sessionStorage.getItem(ROLE_KEY) || "doctor";
  },
  get isAdmin() {
    return this.role === "admin";
  },
  save(token, doctorName, role = "doctor") {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(NAME_KEY, doctorName);
    sessionStorage.setItem(ROLE_KEY, role);
  },
  clear() {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(NAME_KEY);
    sessionStorage.removeItem(ROLE_KEY);
  },
};

function authHeaders(json = true) {
  const headers = json ? { "Content-Type": "application/json" } : {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  return headers;
}

async function handle(res) {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d) => d.msg).join("; ");
    } catch {
      /* non-JSON error body */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

const postJson = (path, payload, headers = { "Content-Type": "application/json" }) =>
  fetch(`${API_BASE}${path}`, { method: "POST", headers, body: JSON.stringify(payload) }).then(handle);

export const api = {
  // ---- Patient-facing (public) ----
  specialties: () => fetch(`${API_BASE}/specialties`).then(handle),

  // Returns { id, full_name, status, access_code, specialty, routing_reason } -- the access code is shown only once.
  createPatient: (payload) => postJson("/patients", payload),

  // items: [{ file, type: "current" | "previous", date: "YYYY-MM-DD" | "" }]
  // Returns { uploaded, failed, results: [{ filename, ok, error?, warning?, ... }] }
  uploadLabReports: (patientId, accessCode, items) => {
    const form = new FormData();
    for (const item of items) {
      form.append("files", item.file);
      form.append("report_types", item.type);
      form.append("report_dates", item.date || "");
    }
    if (accessCode) form.append("access_code", accessCode);
    return fetch(`${API_BASE}/patients/${patientId}/lab-reports`, {
      method: "POST",
      headers: session.token ? { Authorization: `Bearer ${session.token}` } : {},
      body: form,
    }).then(handle);
  },

  checkStatus: (patientId, accessCode) =>
    postJson("/patient-portal/status", { patient_id: Number(patientId), access_code: accessCode }),

  // ---- Doctor-only ----
  login: (email, password) => postJson("/auth/login", { email, password }),

  aiStatus: () => fetch(`${API_BASE}/doctor/ai-status`, { headers: authHeaders() }).then(handle),

  doctorListPatients: () => fetch(`${API_BASE}/doctor/patients`, { headers: authHeaders() }).then(handle),

  generateDraft: (patientId) =>
    fetch(`${API_BASE}/patients/${patientId}/generate-draft`, {
      method: "POST",
      headers: authHeaders(),
    }).then(handle),

  listLabReports: (patientId) =>
    fetch(`${API_BASE}/patients/${patientId}/lab-reports`, { headers: authHeaders() }).then(handle),

  transferPatient: (patientId, specialty, reason) =>
    postJson(`/doctor/patients/${patientId}/transfer`, { specialty, reason }, authHeaders()),

  resetAccessCode: (patientId) => postJson(`/doctor/patients/${patientId}/reset-access-code`, {}, authHeaders()),

  reviewDraft: (draftId, payload) => postJson(`/doctor/review/${draftId}`, payload, authHeaders()),

  // Opens the original uploaded lab report (decrypted by the server) in a new tab.
  openLabFile: async (patientId, reportId) => {
    const win = window.open("", "_blank"); // open first so pop-up blockers allow it
    try {
      const res = await fetch(`${API_BASE}/patients/${patientId}/lab-reports/${reportId}/file`, { headers: authHeaders(false) });
      if (!res.ok) {
        if (win) win.close();
        return handle(res);
      }
      const url = URL.createObjectURL(await res.blob());
      if (win) win.location.href = url;
      else window.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      if (win) win.close();
      throw err;
    }
  },

  // Own profile
  getMe: () => fetch(`${API_BASE}/auth/me`, { headers: authHeaders() }).then(handle),
  updateMe: (payload) =>
    fetch(`${API_BASE}/auth/me`, { method: "PUT", headers: authHeaders(), body: JSON.stringify(payload) }).then(handle),

  // ---- Admin-only ----
  listDoctors: () => fetch(`${API_BASE}/admin/doctors`, { headers: authHeaders() }).then(handle),
  createDoctor: (payload) => postJson("/admin/doctors", payload, authHeaders()),
  setDoctorActive: (id, isActive) => postJson(`/admin/doctors/${id}/active`, { is_active: isActive }, authHeaders()),
  auditLog: (patientId) =>
    fetch(`${API_BASE}/admin/audit-log${patientId ? `?patient_id=${encodeURIComponent(patientId)}` : ""}`, {
      headers: authHeaders(),
    }).then(handle),
  deletePatient: (patientId) =>
    fetch(`${API_BASE}/admin/patients/${patientId}`, { method: "DELETE", headers: authHeaders() }).then(handle),
};
