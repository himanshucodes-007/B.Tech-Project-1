import { useEffect, useState, type FormEvent } from "react";
import { Shield, UserCheck } from "lucide-react";
import { fetchAuditLogs, updateMe, type AuditLogItem } from "../api/auth";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { showToast } = useToast();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [birthDate, setBirthDate] = useState(user?.birth_date || "");
  const [sexAtBirth, setSexAtBirth] = useState(user?.sex_at_birth || "");
  const [saving, setSaving] = useState(false);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);

  useEffect(() => {
    setFullName(user?.full_name || "");
    setBirthDate(user?.birth_date || "");
    setSexAtBirth(user?.sex_at_birth || "");
  }, [user]);

  useEffect(() => {
    fetchAuditLogs(25)
      .then(setAuditLogs)
      .catch(() => {});
  }, []);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await updateMe({
        full_name: fullName.trim(),
        birth_date: birthDate || null,
        sex_at_birth: sexAtBirth || null,
      });
      await refreshUser();
      showToast("Profile updated.", "success");
    } catch {
      showToast("Failed to update profile.", "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Profile &amp; Security Settings</h2>
        <p className="mt-1 text-sm text-slate-600">
          Manage your patient demographics (used for date and reference validation) and inspect your security audit log.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
        >
          <div className="flex items-center gap-2">
            <UserCheck className="h-5 w-5 text-brand-600" />
            <h3 className="text-base font-semibold text-slate-900">Patient Profile</h3>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">Email</label>
            <input
              type="email"
              disabled
              value={user?.email || ""}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">Full Name</label>
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Birth Date</label>
              <input
                type="date"
                value={birthDate}
                onChange={(e) => setBirthDate(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Sex at Birth</label>
              <select
                value={sexAtBirth}
                onChange={(e) => setSexAtBirth(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
              >
                <option value="">Not specified</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </select>
            </div>
          </div>

          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Profile"}
          </button>
        </form>

        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2">
            <Shield className="h-5 w-5 text-brand-600" />
            <h3 className="text-base font-semibold text-slate-900">Recent Access Audit Logs</h3>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Security events recorded for your account without exposing record contents.
          </p>

          <div className="mt-4 max-h-80 overflow-y-auto divide-y divide-slate-100 text-xs">
            {auditLogs.length === 0 ? (
              <p className="py-6 text-center text-slate-400">No audit entries yet.</p>
            ) : (
              auditLogs.map((log) => (
                <div key={log.id} className="flex items-center justify-between py-2.5">
                  <div>
                    <div className="font-semibold text-slate-800">{log.action}</div>
                    <div className="text-slate-500">
                      {log.resource_type} {log.resource_id ? `· ${log.resource_id.slice(0, 8)}...` : ""}
                    </div>
                  </div>
                  <div className="text-right">
                    <span
                      className={`rounded px-1.5 py-0.5 font-medium ${
                        log.status === "success"
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-rose-50 text-rose-700"
                      }`}
                    >
                      {log.status}
                    </span>
                    <div className="mt-1 text-[11px] text-slate-400">
                      {new Date(log.created_at).toLocaleString()}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
