
import { apiRequest } from "../../lib/api";

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface ConversationHistory {
  conversation_id: string;
  messages: ConversationMessage[];
  total: number;
}

export interface MemoryConsent {
  granted: boolean;
  decided: boolean;
  updated_at: string;
}

export interface DailyVoiceUsage {
  is_limit_reached: boolean;
  remaining_seconds: number;
}

export async function getDailyVoiceUsage(): Promise<DailyVoiceUsage> {
  return apiRequest<DailyVoiceUsage>("/voice/daily-usage");
}

export async function getMemoryConsent(): Promise<MemoryConsent> {
  return apiRequest<MemoryConsent>("/memory/consent");
}

export async function setMemoryConsent(
  granted: boolean,
): Promise<MemoryConsent> {
  return apiRequest<MemoryConsent>("/memory/consent", {
    method: "PUT",
    body: { granted },
  });
}

export interface MemoryProposal {
  id: string;
  content: string;
  category: string;
  created_at: string;
  updated_at: string;
}

export interface MemoryProposalList {
  memories: MemoryProposal[];
  total: number;
}

export async function getProposedMemories(): Promise<MemoryProposalList> {
  return apiRequest<MemoryProposalList>("/memory/proposed");
}

export async function reviewMemoryProposal(
  memoryId: string,
  decision: "approved" | "rejected",
): Promise<MemoryProposal> {
  return apiRequest<MemoryProposal>(
    `/memory/proposed/${encodeURIComponent(memoryId)}/review`,
    {
      method: "POST",
      body: { decision },
    },
  );
}

export async function createConversation(
  title = "Conversation with Saara",
): Promise<Conversation> {
  return apiRequest<Conversation>("/conversations", {
    method: "POST",
    body: { title },
  });
}

export async function getConversationHistory(
  conversationId: string,
): Promise<ConversationHistory> {
  return apiRequest<ConversationHistory>(
    `/conversations/${encodeURIComponent(conversationId)}/messages`,
  );
}
