import type {
  AgentEvent,
  Attachment,
  ChatMessage,
  ChatTurnResponse,
  MemoryRecord,
  ToolProposal
} from "@virtualai/contracts";

export type Screen = "chat" | "memory" | "research";

export interface RuntimeHealth {
  status: string;
  model_provider: string;
  speech_enabled: boolean;
  transcription_enabled: boolean;
}

export interface PendingAttachment extends Attachment {
  uploading?: boolean;
}

export interface AppState {
  sessionId?: string;
  messages: ChatMessage[];
  actions: ToolProposal[];
  memory: MemoryRecord[];
  events: AgentEvent[];
}

export interface ChatTurnPayload {
  sessionId?: string;
  userMessage: string;
  attachments?: Attachment[];
  voiceReply?: boolean;
}

export interface MemoryPatch {
  title?: string;
  content?: string;
}

export type ChatTurnResult = ChatTurnResponse;
