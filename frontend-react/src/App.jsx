import { lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import PatientIntake from "./pages/PatientIntake";

const PatientStatus = lazy(() => import("./pages/PatientStatus"));
const DoctorLogin = lazy(() => import("./pages/DoctorLogin"));
const DoctorDashboard = lazy(() => import("./pages/DoctorDashboard"));
const AdminPage = lazy(() => import("./pages/AdminPage"));
const PrivacyNotice = lazy(() => import("./pages/PrivacyNotice"));

function RouteFallback() {
  return (
    <div className="min-h-screen bg-slate-100 flex items-center justify-center text-sm text-slate-500">
      Loading&hellip;
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route path="/" element={<PatientIntake />} />
          <Route path="/status" element={<PatientStatus />} />
          <Route path="/doctor/login" element={<DoctorLogin />} />
          <Route path="/doctor/dashboard" element={<DoctorDashboard />} />
          <Route path="/doctor/admin" element={<AdminPage />} />
          <Route path="/privacy" element={<PrivacyNotice />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
