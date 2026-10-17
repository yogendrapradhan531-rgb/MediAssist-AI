import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import PatientIntake from "./pages/PatientIntake";
import PatientStatus from "./pages/PatientStatus";
import DoctorLogin from "./pages/DoctorLogin";
import DoctorDashboard from "./pages/DoctorDashboard";
import AdminPage from "./pages/AdminPage";
import PrivacyNotice from "./pages/PrivacyNotice";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<PatientIntake />} />
        <Route path="/status" element={<PatientStatus />} />
        <Route path="/doctor/login" element={<DoctorLogin />} />
        <Route path="/doctor/dashboard" element={<DoctorDashboard />} />
        <Route path="/doctor/admin" element={<AdminPage />} />
        <Route path="/privacy" element={<PrivacyNotice />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
