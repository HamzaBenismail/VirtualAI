import { useEffect, useRef, useState } from "react";
import type {
  AgentEvent,
  Attachment,
  ChatMessage,
  MemoryRecord,
  ToolProposal
} from "@virtualai/contracts";
import {
  decideAction,
  deleteMemory,
  fetchHealth,
  fetchPendingActions,
  fetchRecentMemory,
  getRuntimeUrl,
  patchMemory,
  searchMemory,
  sendChatTurn,
  subscribeToEvents,
  transcribeAudio,
  uploadAttachment
} from "./api";
import type { PendingAttachment, RuntimeHealth, Screen } from "./types";

const introMessage: ChatMessage = {
  id: "welcome",
  sessionId: "local",
  role: "assistant",
  content:
    "Local runtime ready. This prototype leans on memory, retrieval, and safe tool use first, then upgrades to a stronger local model when llama.cpp is connected.",
  createdAt: new Date().toISOString(),
  attachments: []
};

function formatTime(value: string) {
  return new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit"
  });
}

function summarizeAction(action: ToolProposal) {
  return `${action.toolName} - ${action.riskLevel} risk`;
}

export function App() {
  const [screen, setScreen] = useState<Screen>("chat");
  const [messages, setMessages] = useState<ChatMessage[]>([introMessage]);
  const [sessionId, setSessionId] = useState<string | undefined>();
  const [actions, setActions] = useState<ToolProposal[]>([]);
  const [memory, setMemory] = useState<MemoryRecord[]>([]);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [health, setHealth] = useState<RuntimeHealth | null>(null);
  const [voiceReply, setVoiceReply] = useState(false);
  const [pendingAttachments, setPendingAttachments] = useState<
    PendingAttachment[]
  >([]);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [status, setStatus] = useState("idle");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {
      setHealth({
        status: "unavailable",
        model_provider: "offline-stub",
        speech_enabled: false,
        transcription_enabled: false
      });
    });

    fetchRecentMemory().then(setMemory).catch(() => {
      setMemory([]);
    });

    fetchPendingActions().then(setActions).catch(() => {
      setActions([]);
    });

    const unsubscribe = subscribeToEvents((event) => {
      setEvents((current) => [event, ...current].slice(0, 24));

      if (event.type === "presence" && typeof event.payload.state === "string") {
        setStatus(event.payload.state);
      }

      if (event.type === "tool_proposal") {
        const nextAction = event.payload.action as ToolProposal;
        setActions((current) =>
          current.some((item) => item.id === nextAction.id)
            ? current
            : [nextAction, ...current]
        );
      }

      if (event.type === "message") {
        const nextMessage = event.payload.message as ChatMessage;
        setMessages((current) =>
          current.some((item) => item.id === nextMessage.id)
            ? current
            : [...current, nextMessage]
        );
      }

      if (event.type === "tool_result") {
        const actionId = event.payload.actionId as string | undefined;
        if (actionId) {
          setActions((current) =>
            current.filter((item) => item.id !== actionId)
          );
        }
      }

      if (event.type === "memory_updated") {
        fetchRecentMemory().then(setMemory).catch(() => {
          setMemory([]);
        });
      }
    });

    return unsubscribe;
  }, []);

  async function handleSendMessage() {
    const trimmed = draft.trim();

    if (!trimmed && pendingAttachments.length === 0) {
      return;
    }

    setBusy(true);
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      sessionId: sessionId ?? "pending",
      role: "user",
      content: trimmed || "Attached files",
      createdAt: new Date().toISOString(),
      attachments: pendingAttachments
    };

    setMessages((current) => [...current, userMessage]);
    setDraft("");

    try {
      const response = await sendChatTurn({
        sessionId,
        userMessage: trimmed,
        attachments: pendingAttachments as Attachment[],
        voiceReply
      });

      setSessionId(response.sessionId);
      setMessages((current) => [...current, response.assistantMessage]);
      setActions(response.pendingActions);
      setMemory(response.retrievedMemory);
      setPendingAttachments([]);
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Runtime request failed.";
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          sessionId: sessionId ?? "local",
          role: "assistant",
          content: `The runtime could not complete that turn: ${message}`,
          createdAt: new Date().toISOString(),
          attachments: []
        }
      ]);
    } finally {
      setBusy(false);
    }
  }

  async function handleAttachmentSelection(
    event: React.ChangeEvent<HTMLInputElement>
  ) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";

    if (files.length === 0) {
      return;
    }

    const placeholders = files.map((file) => ({
      id: crypto.randomUUID(),
      name: file.name,
      kind: file.type.startsWith("image/")
        ? ("image" as const)
        : ("file" as const),
      mimeType: file.type || "application/octet-stream",
      uploading: true
    }));

    setPendingAttachments((current) => [...current, ...placeholders]);

    for (const file of files) {
      try {
        const uploaded = await uploadAttachment(file);
        setPendingAttachments((current) =>
          current.map((item) =>
            item.name === file.name && item.uploading ? uploaded : item
          )
        );
      } catch {
        setPendingAttachments((current) =>
          current.filter((item) => item.name !== file.name || !item.uploading)
        );
      }
    }
  }

  async function toggleRecording() {
    if (recording) {
      recorderRef.current?.stop();
      setRecording(false);
      return;
    }

    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const recorder = new MediaRecorder(stream);
    chunksRef.current = [];
    recorderRef.current = recorder;
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunksRef.current.push(event.data);
      }
    };
    recorder.onstop = async () => {
      const blob = new Blob(chunksRef.current, { type: "audio/webm" });

      try {
        const result = await transcribeAudio(blob);
        setDraft((current) =>
          current ? `${current.trim()} ${result.text}` : result.text
        );
      } catch {
        setDraft((current) =>
          current
            ? `${current.trim()} [voice transcription unavailable]`
            : "[voice transcription unavailable]"
        );
      }

      stream.getTracks().forEach((track) => track.stop());
    };

    recorder.start();
    setRecording(true);
  }

  async function handleMemorySearch(nextQuery: string) {
    setQuery(nextQuery);

    if (!nextQuery.trim()) {
      const recent = await fetchRecentMemory();
      setMemory(recent);
      return;
    }

    const results = await searchMemory(nextQuery);
    setMemory(results);
  }

  async function handleMemoryUpdate(record: MemoryRecord) {
    const title = window.prompt("Edit memory title", record.title);
    const content = window.prompt("Edit memory content", record.content);

    if (!title || !content) {
      return;
    }

    const updated = await patchMemory(record.sourceTable, record.id, {
      title,
      content
    });

    setMemory((current) =>
      current.map((item) => (item.id === updated.id ? updated : item))
    );
  }

  async function handleMemoryDelete(record: MemoryRecord) {
    await deleteMemory(record.sourceTable, record.id);
    setMemory((current) => current.filter((item) => item.id !== record.id));
  }

  async function handleActionDecision(action: ToolProposal, approved: boolean) {
    await decideAction(action.id, {
      approved,
      note: approved ? "Approved from desktop shell" : "Rejected from desktop shell"
    });

    setActions((current) => current.filter((item) => item.id !== action.id));
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand-card">
          <div className="brand-badge">VirtualAI</div>
          <h1>Thin-Model Assistant</h1>
          <p>
            Local memory, safe tools, and an offline-first runtime built for
            iterative self-teaching.
          </p>
        </div>

        <nav className="nav">
          {(["chat", "memory", "research"] as Screen[]).map((item) => (
            <button
              key={item}
              className={screen === item ? "nav-button active" : "nav-button"}
              onClick={() => setScreen(item)}
              type="button"
            >
              {item}
            </button>
          ))}
        </nav>

        <div className="system-card">
          <h2>Runtime</h2>
          <dl>
            <div>
              <dt>Status</dt>
              <dd>{health?.status ?? "checking"}</dd>
            </div>
            <div>
              <dt>Brain</dt>
              <dd>{health?.model_provider ?? "offline-stub"}</dd>
            </div>
            <div>
              <dt>Speech</dt>
              <dd>{health?.speech_enabled ? "enabled" : "optional"}</dd>
            </div>
            <div>
              <dt>Runtime</dt>
              <dd>{getRuntimeUrl()}</dd>
            </div>
          </dl>
        </div>

        <div className="event-card">
          <h2>Presence</h2>
          <div className={`presence-chip ${status}`}>{status}</div>
          <p>Latest runtime signals</p>
          <ul className="event-list">
            {events.length === 0 && <li>No runtime events yet.</li>}
            {events.map((event) => (
              <li key={`${event.createdAt}-${event.type}`}>
                <strong>{event.type}</strong>
                <span>{formatTime(event.createdAt)}</span>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      <main className="main-panel">
        {screen === "chat" && (
          <section className="panel chat-panel">
            <header className="panel-header">
              <div>
                <span className="eyebrow">Conversation</span>
                <h2>Agent Loop</h2>
              </div>
              <label className="toggle">
                <input
                  checked={voiceReply}
                  onChange={(event) => setVoiceReply(event.target.checked)}
                  type="checkbox"
                />
                <span>Spoken replies</span>
              </label>
            </header>

            <div className="message-list">
              {messages.map((message) => (
                <article
                  key={message.id}
                  className={`message-card ${message.role}`}
                >
                  <div className="message-meta">
                    <strong>{message.role}</strong>
                    <span>{formatTime(message.createdAt)}</span>
                  </div>
                  <p>{message.content}</p>
                  {message.attachments && message.attachments.length > 0 && (
                    <div className="attachment-row">
                      {message.attachments.map((attachment) => (
                        <span className="attachment-chip" key={attachment.id}>
                          {attachment.kind}: {attachment.name}
                        </span>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>

            <div className="composer">
              <textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Describe what you want, what to remember, or which device action to plan."
                rows={5}
              />

              <div className="composer-actions">
                <div className="row">
                  <label className="upload-button">
                    <input
                      accept="image/*,.txt,.md,.pdf,.json,.wav,.mp3,.webm"
                      multiple
                      onChange={handleAttachmentSelection}
                      type="file"
                    />
                    Attach files
                  </label>
                  <button
                    className={recording ? "secondary danger" : "secondary"}
                    onClick={toggleRecording}
                    type="button"
                  >
                    {recording ? "Stop Mic" : "Voice Input"}
                  </button>
                </div>
                <button
                  className="primary"
                  disabled={busy}
                  onClick={handleSendMessage}
                  type="button"
                >
                  {busy ? "Thinking..." : "Send Turn"}
                </button>
              </div>

              {pendingAttachments.length > 0 && (
                <div className="attachment-row">
                  {pendingAttachments.map((attachment) => (
                    <span className="attachment-chip" key={attachment.id}>
                      {attachment.name}
                      {attachment.uploading ? " - uploading" : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {screen === "memory" && (
          <section className="panel memory-panel">
            <header className="panel-header">
              <div>
                <span className="eyebrow">Long-Term Memory</span>
                <h2>Review Learned Notes</h2>
              </div>
              <input
                className="memory-search"
                onChange={(event) => {
                  handleMemorySearch(event.target.value).catch(() => {
                    setMemory([]);
                  });
                }}
                placeholder="Search remembered facts, episodes, and artifacts"
                value={query}
              />
            </header>

            <div className="memory-grid">
              {memory.length === 0 && (
                <article className="memory-card empty">
                  <h3>No memory results yet</h3>
                  <p>
                    The reflection worker fills this view after conversation
                    turns and attachment ingestion.
                  </p>
                </article>
              )}
              {memory.map((record) => (
                <article className="memory-card" key={record.id}>
                  <div className="memory-meta">
                    <span>{record.sourceTable}</span>
                    <span>{formatTime(record.createdAt)}</span>
                  </div>
                  <h3>{record.title}</h3>
                  <p>{record.content}</p>
                  <div className="memory-actions">
                    <button
                      className="secondary"
                      onClick={() => {
                        handleMemoryUpdate(record).catch(() => undefined);
                      }}
                      type="button"
                    >
                      Edit
                    </button>
                    <button
                      className="secondary danger"
                      onClick={() => {
                        handleMemoryDelete(record).catch(() => undefined);
                      }}
                      type="button"
                    >
                      Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}

        {screen === "research" && (
          <section className="panel research-panel">
            <header className="panel-header">
              <div>
                <span className="eyebrow">Research Track</span>
                <h2>Tiny Core Experiments</h2>
              </div>
            </header>

            <div className="research-grid">
              <article className="research-card">
                <h3>Objective</h3>
                <p>
                  Measure how far a small model can go when memory, retrieval,
                  and tool traces carry most of the intelligence burden.
                </p>
              </article>
              <article className="research-card">
                <h3>Training Data</h3>
                <p>
                  Curated dialogue structure, tool traces, formatting tasks, and
                  user-owned notes only. No giant web-scale corpus.
                </p>
              </article>
              <article className="research-card">
                <h3>Evaluation</h3>
                <p>
                  Check formatting, retrieved-memory recall, and tool-choice
                  classification before caring about broad general knowledge.
                </p>
              </article>
            </div>
          </section>
        )}
      </main>

      <aside className="action-rail">
        <div className="rail-card">
          <span className="eyebrow">Approvals</span>
          <h2>Action Queue</h2>
          <p>
            Low-risk reads can auto-run. High-risk actions stay here until you
            approve them.
          </p>
        </div>

        <div className="action-list">
          {actions.length === 0 && (
            <article className="action-card empty">
              <h3>No pending actions</h3>
              <p>
                Ask the assistant to run PowerShell, launch apps, or change
                files to see approval cards here.
              </p>
            </article>
          )}

          {actions.map((action) => (
            <article className="action-card" key={action.id}>
              <div className="action-meta">
                <strong>{summarizeAction(action)}</strong>
                <span>{action.status}</span>
              </div>
              <p>{action.reasoning}</p>
              <pre>{JSON.stringify(action.input, null, 2)}</pre>
              <div className="memory-actions">
                <button
                  className="primary"
                  disabled={action.status !== "pending"}
                  onClick={() => {
                    handleActionDecision(action, true).catch(() => undefined);
                  }}
                  type="button"
                >
                  Approve
                </button>
                <button
                  className="secondary danger"
                  disabled={action.status !== "pending"}
                  onClick={() => {
                    handleActionDecision(action, false).catch(() => undefined);
                  }}
                  type="button"
                >
                  Reject
                </button>
              </div>
            </article>
          ))}
        </div>
      </aside>
    </div>
  );
}
