import type {
  AgentEvent,
  ApprovalDecision,
  Attachment,
  ChatTurnRequest,
  ChatTurnResponse,
  MemoryRecord,
  ToolProposal
} from "@virtualai/contracts";
import type { MemoryPatch, RuntimeHealth } from "./types";

declare global {
  interface Window {
    virtualAI?: {
      platform: string;
      runtimeUrl: string;
    };
  }
}

const runtimeUrl = window.virtualAI?.runtimeUrl ?? "http://127.0.0.1:8765";

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || `Request failed with ${response.status}`);
  }

  return (await response.json()) as T;
}

export function getRuntimeUrl() {
  return runtimeUrl;
}

export async function fetchHealth(): Promise<RuntimeHealth> {
  const response = await fetch(`${runtimeUrl}/health`);
  return parseJson<RuntimeHealth>(response);
}

export async function sendChatTurn(
  payload: ChatTurnRequest
): Promise<ChatTurnResponse> {
  const response = await fetch(`${runtimeUrl}/chat/turn`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(payload)
  });

  return parseJson<ChatTurnResponse>(response);
}

export async function uploadAttachment(file: File): Promise<Attachment> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${runtimeUrl}/attachments/ingest`, {
    method: "POST",
    body: formData
  });

  return parseJson<Attachment>(response);
}

export async function transcribeAudio(blob: Blob): Promise<{ text: string }> {
  const formData = new FormData();
  formData.append("file", blob, "microphone.webm");

  const response = await fetch(`${runtimeUrl}/audio/transcribe`, {
    method: "POST",
    body: formData
  });

  return parseJson<{ text: string }>(response);
}

export async function speakText(text: string): Promise<{ ok: boolean }> {
  const response = await fetch(`${runtimeUrl}/speech/speak`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({ text })
  });

  return parseJson<{ ok: boolean }>(response);
}

export async function searchMemory(query: string): Promise<MemoryRecord[]> {
  const response = await fetch(
    `${runtimeUrl}/memory/search?query=${encodeURIComponent(query)}`
  );
  return parseJson<MemoryRecord[]>(response);
}

export async function fetchRecentMemory(): Promise<MemoryRecord[]> {
  const response = await fetch(`${runtimeUrl}/memory/recent`);
  return parseJson<MemoryRecord[]>(response);
}

export async function patchMemory(
  sourceTable: string,
  recordId: string,
  patch: MemoryPatch
): Promise<MemoryRecord> {
  const response = await fetch(`${runtimeUrl}/memory/${sourceTable}/${recordId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(patch)
  });

  return parseJson<MemoryRecord>(response);
}

export async function deleteMemory(
  sourceTable: string,
  recordId: string
): Promise<{ ok: boolean }> {
  const response = await fetch(`${runtimeUrl}/memory/${sourceTable}/${recordId}`, {
    method: "DELETE"
  });

  return parseJson<{ ok: boolean }>(response);
}

export async function fetchPendingActions(
  sessionId?: string
): Promise<ToolProposal[]> {
  const query = sessionId
    ? `?session_id=${encodeURIComponent(sessionId)}`
    : "";
  const response = await fetch(`${runtimeUrl}/actions/pending${query}`);
  return parseJson<ToolProposal[]>(response);
}

export async function decideAction(
  actionId: string,
  decision: ApprovalDecision
): Promise<ToolProposal> {
  const route = decision.approved ? "approve" : "reject";
  const response = await fetch(`${runtimeUrl}/actions/${actionId}/${route}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(decision)
  });

  return parseJson<ToolProposal>(response);
}

export function subscribeToEvents(onEvent: (event: AgentEvent) => void) {
  const source = new EventSource(`${runtimeUrl}/events`);

  source.onmessage = (message) => {
    const payload = JSON.parse(message.data) as AgentEvent;
    onEvent(payload);
  };

  source.onerror = () => {
    source.close();
  };

  return () => source.close();
}
