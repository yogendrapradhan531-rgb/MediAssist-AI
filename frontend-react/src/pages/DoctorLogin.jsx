import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { api, session } from "../lib/api";

export default function DoctorLogin() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const data = await api.login(email, password);
      session.save(data.access_token, data.doctor_name, data.role);
      navigate("/doctor/dashboard");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 flex justify-center items-center px-4">
      <div className="w-full max-w-sm bg-white rounded-2xl shadow-lg p-8">
        <div className="flex items-center gap-2 mb-1">
          <ShieldCheck className="text-blue-800" size={26} />
          <h1 className="text-xl font-bold text-blue-900">MediAssist AI</h1>
        </div>
        <p className="text-slate-500 text-sm mb-6">Doctor Portal &mdash; Sign In</p>

        {/* Only shown by the local dev server (npm run dev), never in a production build */}
        {import.meta.env.DEV && (
          <div className="bg-blue-50 border border-blue-100 rounded-lg text-xs text-slate-600 p-3 mb-5">
            Dev demo login &mdash; email: <strong>doctor@mediassist.local</strong>, password:{" "}
            <strong>doctor123</strong>
          </div>
        )}

        <form onSubmit={submit} className="space-y-4">
          <label className="block">
            <span className="block text-sm font-semibold text-slate-700 mb-1">Email</span>
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="input"
              required
            />
          </label>
          <label className="block">
            <span className="block text-sm font-semibold text-slate-700 mb-1">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input"
              required
            />
          </label>
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-blue-900 hover:bg-blue-950 disabled:opacity-60 text-white font-semibold py-2.5 rounded-lg transition"
          >
            {loading ? "Signing in…" : "Sign In"}
          </button>
        </form>

        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

        <div className="text-center mt-6">
          <Link to="/" className="text-blue-800 text-xs font-semibold hover:underline">
            &larr; Back to Patient Intake
          </Link>
        </div>
      </div>
    </div>
  );
}
