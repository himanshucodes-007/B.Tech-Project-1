import { apiClient } from "./client";

export interface SourceCitation {
  id: string;
  document_id: string;
  document_title: string;
  original_filename: string | null;
  page_number: number;
  chunk_id: string | null;
  quote_excerpt: string;
  relevance_score: number | null;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  route_taken: string | null;
  verification_status: string | null;
  analytical_payload: Record<string, unknown> | null;
  created_at: string;
  citations: SourceCitation[];
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[];
}

export async function listChatSessions(): Promise<ChatSession[]> {
  const { data } = await apiClient.get<ChatSession[]>("/chat/sessions");
  return data;
}

export async function createChatSession(title = "New Medical Consultation"): Promise<ChatSession> {
  const { data } = await apiClient.post<ChatSession>("/chat/sessions", { title });
  return data;
}

export async function getChatSession(sessionId: string): Promise<ChatSessionDetail> {
  const { data } = await apiClient.get<ChatSessionDetail>(`/chat/sessions/${sessionId}`);
  return data;
}

export async function deleteChatSession(sessionId: string): Promise<void> {
  await apiClient.delete(`/chat/sessions/${sessionId}`);
}

export async function askAssistant(
  sessionId: string,
  question: string,
  documentId?: string
): Promise<ChatMessage> {
  const { data } = await apiClient.post<ChatMessage>(
    `/chat/sessions/${sessionId}/ask`,
    { question, document_id: documentId || null },
    { timeout: 90000 }
  );
  return data;
}
