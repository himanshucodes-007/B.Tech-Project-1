import { apiClient } from "./client";

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  birth_date: string | null;
  sex_at_birth: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: UserProfile;
}

export interface AuditLogItem {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  status: string;
  created_at: string;
}

export async function registerUser(payload: {
  email: string;
  password: string;
  full_name: string;
  birth_date?: string | null;
  sex_at_birth?: string | null;
}): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>("/auth/register", payload);
  return data;
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>("/auth/login", payload);
  return data;
}

export async function fetchMe(): Promise<UserProfile> {
  const { data } = await apiClient.get<UserProfile>("/auth/me");
  return data;
}

export async function updateMe(payload: {
  full_name?: string;
  birth_date?: string | null;
  sex_at_birth?: string | null;
}): Promise<UserProfile> {
  const { data } = await apiClient.patch<UserProfile>("/auth/me", payload);
  return data;
}

export async function fetchAuditLogs(limit = 30): Promise<AuditLogItem[]> {
  const { data } = await apiClient.get<AuditLogItem[]>("/auth/audit-logs", {
    params: { limit },
  });
  return data;
}
