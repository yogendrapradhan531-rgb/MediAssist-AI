// Central place for the backend URL. Change this after deployment.
export const API_BASE = "http://127.0.0.1:8000";

function authHeaders() {
  const token = localStorage.getItem("mediassist_token");
  return token
    ? { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    : { "Content-Type": "application/json" };
}

async function handle(res) {
  if (!res.ok) {
    let detail = "Request failed";
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch (e) {
      /* ignore */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const api = {
  // Phase 1 -- patient intake
  createPatient: (payload) =>
    fetch(`${API_BASE}/patients`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(handle),

  listPatients: () => fetch(`${API_BASE}/patients`).then(handle),

  // Phase 4 -- OCR lab report upload
  uploadLabReport: (patientId, file) => {
    const form = new FormData();
    form.append("file", file);
    return fetch(`${API_BASE}/patients/${patientId}/upload-lab-report`, {
      method: "POST",
      body: form,
    }).then(handle);
  },

  // Phase 2 -- AI draft generation
  generateDraft: (patientId) =>
    fetch(`${API_BASE}/patients/${patientId}/generate-draft`, { method: "POST" }).then(handle),

  // Phase 3 -- doctor auth + dashboard
  login: (email, password) =>
    fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    }).then(handle),

  doctorListPatients: () =>
    fetch(`${API_BASE}/doctor/patients`, { headers: authHeaders() }).then(handle),

  reviewDraft: (draftId, payload) =>
    fetch(`${API_BASE}/doctor/review/${draftId}`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify(payload),
    }).then(handle),
};
