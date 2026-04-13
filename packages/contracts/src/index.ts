export type PresenceState =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "acting";

export type ToolRiskLevel = "low" | "medium" | "high";
export type ToolStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "completed"
  | "failed";

export type MemorySourceTable = "facts" | "episodes" | "artifacts";
export type AttachmentKind = "image" | "audio" | "file";

export interface Attachment {
  id: string;
  name: string;
  kind: AttachmentKind;
  mimeType: string;
  path?: string;
  text?: string;
  createdAt?: string;
}

export interface ChatMessage {
  id: string;
  sessionId: string;
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  createdAt: string;
  attachments?: Attachment[];
}

export interface ToolProposal {
  id: string;
  sessionId: string;
  toolName: string;
  reasoning: string;
  riskLevel: ToolRiskLevel;
  requiresApproval: boolean;
  input: Record<string, unknown>;
  status: ToolStatus;
  createdAt: string;
  updatedAt?: string;
}

export interface ApprovalDecision {
  approved: boolean;
  reviewer?: string;
  note?: string;
}

export interface MemoryRecord {
  id: string;
  sourceTable: MemorySourceTable;
  title: string;
  content: string;
  metadata: Record<string, unknown>;
  score?: number;
  createdAt: string;
  updatedAt?: string;
}

export interface ToolResult {
  id: string;
  toolName: string;
  success: boolean;
  output: string;
  metadata: Record<string, unknown>;
  createdAt: string;
}

export interface ChatTurnRequest {
  sessionId?: string;
  userMessage: string;
  attachments?: Attachment[];
  voiceReply?: boolean;
}

export interface ChatTurnResponse {
  sessionId: string;
  assistantMessage: ChatMessage;
  pendingActions: ToolProposal[];
  toolResults: ToolResult[];
  retrievedMemory: MemoryRecord[];
  presence: PresenceState;
}

export interface AgentEvent {
  type:
    | "presence"
    | "message"
    | "tool_proposal"
    | "tool_result"
    | "memory_updated";
  payload: Record<string, unknown>;
  createdAt: string;
}
