import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity as ActivityIcon,
  ArrowUp,
  Bot,
  Check,
  ChevronRight,
  CircleStop,
  FilePlus2,
  FolderLock,
  Goal as GoalIcon,
  HardDrive,
  Home,
  Import,
  LockKeyhole,
  MessageSquare,
  Plus,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  Sparkles,
  Unplug,
  Wrench,
  X
} from "lucide-react";
import { api, uploadAttachment } from "./api";
import type { Activity, ChatResult, Goal, Message, Permission, PermissionRequest, Skill, Status, Today } from "./types";

type Page = "today" | "chat" | "skills" | "goals" | "activity" | "connections" | "settings";

const navigation: { id: Page; label: string; icon: typeof MessageSquare; section?: boolean }[] = [
  { id: "today", label: "Today", icon: Home },
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "skills", label: "Skills", icon: Sparkles },
  { id: "goals", label: "Goals", icon: GoalIcon },
  { id: "activity", label: "Activity", icon: ActivityIcon },
  { id: "connections", label: "Connections", icon: Unplug, section: true },
  { id: "settings", label: "Settings", icon: SettingsIcon }
];

const time = (value?: number) => value ? new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(value * 1000) : "Never";

function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [page, setPage] = useState<Page>("today");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setStatus(await api<Status>("/api/status"));
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "OMEGA could not reach its local core.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(refresh, 3000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  if (loading) return <CenteredState title="Starting OMEGA" detail="Opening your private local workspace…" spinning />;
  if (!status) return <CenteredState title="Local core unavailable" detail={error} action={<button className="button primary" onClick={refresh}><RefreshCw size={15} /> Retry</button>} />;
  if (!status.onboarding_complete) return <Onboarding status={status} refresh={refresh} />;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="wordmark"><span className="omega-mark">Ω</span><span>OMEGA</span></div>
        <nav aria-label="Primary navigation">
          {navigation.map(({ id, label, icon: Icon, section }) => (
            <div key={id} className={section ? "nav-section" : undefined}>
              {section && <div className="nav-rule" />}
              <button className={`nav-item ${page === id ? "selected" : ""}`} onClick={() => setPage(id)} aria-current={page === id ? "page" : undefined}>
                <Icon size={17} strokeWidth={1.7} />{label}
              </button>
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="privacy-line"><ShieldCheck size={15} /><span>Private on this device</span></div>
          <span className="version">Version {status.version}</span>
        </div>
      </aside>
      <main className="main-area">
        <header className="statusbar">
          <span className={`status-dot ${status.model.installed && status.hardware.cuda ? "online" : "warning"}`} />
          <span>Local</span><span className="status-separator">·</span>
          <span>{status.model.model}</span><span className="status-separator">·</span>
          <span>{status.hardware.cuda ? "GPU" : "CPU fallback"}</span>
          <span className="status-spacer" />
          <span className="muted">{status.skill_count} ready capabilities</span>
        </header>
        {error && <div className="error-banner"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss"><X size={15} /></button></div>}
        <div className="page-frame">
          {page === "today" && <TodayPage onNavigate={setPage} onError={setError} />}
          {page === "chat" && <ChatPage onError={setError} />}
          {page === "skills" && <SkillsPage onError={setError} />}
          {page === "goals" && <GoalsPage onError={setError} />}
          {page === "activity" && <ActivityPage onError={setError} />}
          {page === "connections" && <ConnectionsPage status={status} />}
          {page === "settings" && <SettingsPage status={status} refresh={refresh} onError={setError} />}
        </div>
      </main>
    </div>
  );
}

function CenteredState({ title, detail, spinning, action }: { title: string; detail: string; spinning?: boolean; action?: React.ReactNode }) {
  return <div className="centered-state">{spinning ? <div className="spinner" /> : <span className="state-symbol">Ω</span>}<h1>{title}</h1><p>{detail}</p>{action}</div>;
}

function Onboarding({ status, refresh }: { status: Status; refresh: () => Promise<void> }) {
  const [step, setStep] = useState(1);
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await work(); await refresh(); } catch (reason) { setError(reason instanceof Error ? reason.message : "Setup could not continue."); }
    finally { setBusy(false); }
  };
  const install = () => run(() => api("/api/model/install", "POST"));
  const installEngine = () => run(() => api("/api/engine/install", "POST"));
  const approveFolder = () => run(async () => { if (folder.trim()) await api("/api/roots", "POST", { path: folder.trim() }); setStep(4); });
  const finish = () => run(async () => { await api("/api/onboarding/complete", "POST"); });
  const jobRunning = ["starting", "running"].includes(status.model_job.state);

  return <div className="onboarding-shell">
    <div className="onboarding-brand"><span className="omega-mark">Ω</span> OMEGA</div>
    <section className="onboarding-panel">
      <div className="step-count">STEP {step} OF 4</div>
      {step === 1 && <>
        <h1>Your intelligence, kept local.</h1>
        <p>OMEGA learns verified workflows from work you complete together. Your conversations, skills, and files stay on this device.</p>
        <div className="hardware-row"><HardDrive size={20} /><div><strong>{status.hardware.gpu || "No NVIDIA GPU detected"}</strong><span>{status.hardware.cuda ? `${Math.round(status.hardware.vram_mb / 1024)} GB VRAM · CUDA ready` : "OMEGA can still run with a compatible CPU model"}</span></div><Check size={18} className="success" /></div>
        <button className="button primary wide" onClick={() => setStep(2)}>Continue <ChevronRight size={16} /></button>
      </>}
      {step === 2 && <>
        <h1>Set up the local cortex.</h1>
        <p>Qwen3.5 4B is selected for this hardware. It runs on your GPU after one local download.</p>
        <div className="model-box"><div><span className={`status-dot ${status.model.installed ? "online" : "warning"}`} /><strong>{status.model.model}</strong></div><span>{status.model.installed ? "Installed and ready" : status.model.available ? "Local engine ready" : "Local engine unavailable"}</span></div>
        {jobRunning && <div className="progress-wrap"><div className="progress-track"><span style={{ width: `${Math.max(3, status.model_job.progress)}%` }} /></div><span>{status.model_job.status || "Downloading"} · {status.model_job.progress}%</span></div>}
        {status.model_job.state === "error" && <p className="inline-error">{status.model_job.status}</p>}
        {status.model.installed ? <button className="button primary wide" onClick={() => setStep(3)}>Continue <ChevronRight size={16} /></button> : <button className="button primary wide" disabled={busy || jobRunning} onClick={status.model.available ? install : installEngine}>{jobRunning ? "Working…" : status.model.available ? "Download local model" : "Install local engine"}</button>}
      </>}
      {step === 3 && <>
        <h1>Approve a working folder.</h1>
        <p>OMEGA only reads and changes files inside folders you explicitly approve. You can change this any time.</p>
        <label className="field-label" htmlFor="initial-folder">Folder path</label>
        <input id="initial-folder" className="text-input" value={folder} onChange={event => setFolder(event.target.value)} placeholder="C:\Users\You\Documents" />
        <button className="button primary wide" disabled={busy || !folder.trim()} onClick={approveFolder}><FolderLock size={16} /> Approve and continue</button>
        <button className="text-button" onClick={() => setStep(4)}>Skip for now</button>
      </>}
      {step === 4 && <>
        <h1>Ready to work.</h1>
        <p>The health check passed. OMEGA will ask before high-impact actions and keeps an inspectable local activity history.</p>
        <div className="health-list"><span><Check size={15} /> Local core</span><span><Check size={15} /> Persistent storage</span><span><Check size={15} /> {status.model.model}</span><span><Check size={15} /> Permission boundary</span></div>
        <button className="button primary wide" disabled={busy || !status.model.installed} onClick={finish}>Open OMEGA <ArrowUp size={16} /></button>
      </>}
      {error && <p className="inline-error">{error}</p>}
    </section>
  </div>;
}

function ChatPage({ onError }: { onError: (message: string) => void }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<PermissionRequest | null>(null);
  const [attachments, setAttachments] = useState<{ name: string; path: string; size: number }[]>([]);
  const [taskId, setTaskId] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const load = useCallback(async () => setMessages((await api<{ messages: Message[] }>("/api/messages")).messages), []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);

  const send = async (event?: FormEvent) => {
    event?.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    const id = crypto.randomUUID();
    setTaskId(id); setBusy(true); setInput("");
    setMessages(current => [...current, { id, ts: Date.now() / 1000, role: "user", content: text, metadata: {} }]);
    try {
      const result = await api<ChatResult>("/api/chat", "POST", { message: text, attachments, task_id: id });
      if (result.permission_request) setPending(result.permission_request);
      setAttachments([]);
      await load();
    } catch (reason) { onError(reason instanceof Error ? reason.message : "The request could not be completed."); await load(); }
    finally { setBusy(false); setTaskId(""); }
  };
  const stop = async () => { if (taskId) await api("/api/chat/cancel", "POST", { task_id: taskId }); setBusy(false); };
  const confirm = async (approve: boolean, standing = false) => {
    if (!pending) return;
    setBusy(true);
    try { await api("/api/confirm", "POST", { id: pending.id, approve, standing }); setPending(null); await load(); }
    catch (reason) { onError(reason instanceof Error ? reason.message : "The confirmation could not be completed."); }
    finally { setBusy(false); }
  };
  const attach = async (files: FileList | null) => {
    if (!files?.length) return;
    try { const uploaded = await uploadAttachment(files[0]); setAttachments(current => [...current, uploaded]); }
    catch (reason) { onError(reason instanceof Error ? reason.message : "Attachment failed."); }
  };

  return <div className="chat-page">
    <div className="conversation" aria-live="polite">
      {messages.length === 0 && <div className="empty-chat"><span className="empty-mark">Ω</span><h1>What are we working on?</h1><p>Ask naturally. OMEGA can use approved files, documents, tables, local notes, tasks, and the controlled browser.</p></div>}
      {messages.map(message => <article key={message.id} className={`message ${message.role}`}><div className="message-role">{message.role === "user" ? "You" : "OMEGA"}</div><div className="message-body">{message.content}</div>{typeof message.metadata?.cortex_calls === "number" && <div className="message-meta">{message.metadata.cortex_calls === 0 ? "Local skill · no cortex call" : `Local cortex · ${message.metadata.cortex_calls} call${message.metadata.cortex_calls === 1 ? "" : "s"}`}</div>}</article>)}
      {busy && <article className="message assistant thinking"><div className="message-role">OMEGA</div><div className="thinking-line"><span /><span /><span /></div></article>}
      <div ref={end} />
    </div>
    <form className="composer" onSubmit={send}>
      {attachments.length > 0 && <div className="attachment-row">{attachments.map(item => <span key={item.path}><FilePlus2 size={13} />{item.name}<button type="button" onClick={() => setAttachments(list => list.filter(file => file.path !== item.path))}><X size={12} /></button></span>)}</div>}
      <textarea value={input} onChange={event => setInput(event.target.value)} onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(); } }} placeholder="Message OMEGA" rows={1} aria-label="Message OMEGA" />
      <div className="composer-actions"><label className="icon-button" aria-label="Attach file"><FilePlus2 size={18} /><input type="file" hidden onChange={event => void attach(event.target.files)} /></label><span className="composer-hint">Enter to send · Shift+Enter for a new line</span>{busy ? <button type="button" className="send-button stop" onClick={stop} aria-label="Stop generation"><CircleStop size={18} /></button> : <button type="submit" className="send-button" disabled={!input.trim()} aria-label="Send message"><ArrowUp size={18} /></button>}</div>
    </form>
    {pending && <div className="modal-backdrop" role="presentation"><section className="modal" role="dialog" aria-modal="true" aria-labelledby="permission-title"><div className="modal-icon"><LockKeyhole size={20} /></div><h2 id="permission-title">Permission required</h2><p>OMEGA wants to run <strong>{pending.tool.replaceAll("_", " ")}</strong>.</p><div className="permission-scope">{pending.scopes.map(scope => <span key={scope}>{scope}</span>)}</div><pre>{JSON.stringify(pending.arguments, null, 2)}</pre><div className="modal-actions"><button className="button" onClick={() => void confirm(false)}>Decline</button><button className="button primary" onClick={() => void confirm(true)}>Allow once</button></div></section></div>}
  </div>;
}

function PageHeader({ title, detail, action }: { title: string; detail: string; action?: React.ReactNode }) {
  return <header className="page-header"><div><h1>{title}</h1><p>{detail}</p></div>{action}</header>;
}

function TodayPage({ onNavigate, onError }: { onNavigate: (page: Page) => void; onError: (message: string) => void }) {
  const [today, setToday] = useState<Today | null>(null);
  const load = useCallback(async () => { try { setToday(await api<Today>("/api/today")); } catch (reason) { onError(reason instanceof Error ? reason.message : "Today could not be loaded."); } }, [onError]);
  useEffect(() => { void load(); }, [load]);
  return <div className="standard-page today-page"><PageHeader title="Today" detail="The next useful work, what needs attention, and how OMEGA is improving." action={<button className="button" onClick={load}><RefreshCw size={15} /> Refresh</button>} />
    <div className="today-grid">
      <section className="today-card today-primary"><div className="card-heading"><span>Next actions</span><button onClick={() => onNavigate("goals")}>View goals <ChevronRight size={14} /></button></div>{today?.next_actions.length ? today.next_actions.map(goal => <button className="today-row" key={goal.id} onClick={() => onNavigate("goals")}><span className="goal-state" /><span><strong>{goal.next_action}</strong><small>{goal.title}</small></span><ChevronRight size={15} /></button>) : <p className="card-empty">Add a goal with a concrete next action to keep long-running work moving.</p>}</section>
      <section className="today-card"><div className="card-heading"><span>Needs attention</span><button onClick={() => onNavigate("skills")}>View skills <ChevronRight size={14} /></button></div>{today?.needs_attention.length ? today.needs_attention.map(skill => <button className="today-row" key={skill.id} onClick={() => onNavigate("skills")}><span className="attention-mark">!</span><span><strong>{skill.description.split(" (")[0]}</strong><small>Reality or dependency changed</small></span><ChevronRight size={15} /></button>) : <p className="card-empty">No capabilities are waiting for review.</p>}</section>
      <section className="today-card"><div className="card-heading"><span>Work opportunities</span><span className="shadow-label">Shadow only</span></div>{!today?.work_insights.enabled ? <p className="card-empty">Work insights are off. Enable the private, structured shadow mode in Settings to surface repeated-work candidates.</p> : today.opportunities.length ? today.opportunities.map(item => <div className="today-row static" key={item.id}><span className="opportunity-mark">◇</span><span><strong>{item.workflow}</strong><small>{item.mode.replaceAll("_", " ")} · {Math.round(item.confidence * 100)}% confidence</small></span></div>) : <p className="card-empty">Not enough repeated cases yet. OMEGA will only suggest after measured evidence.</p>}</section>
      <section className="today-card"><div className="card-heading"><span>Recent growth</span><button onClick={() => onNavigate("activity")}>Open activity <ChevronRight size={14} /></button></div>{today?.recent_growth.length ? today.recent_growth.slice(0, 5).map(item => <div className="today-row static" key={item.id}><span className={`timeline-dot ${item.status}`} /><span><strong>{item.title}</strong><small>{time(item.ts)}</small></span></div>) : <p className="card-empty">Complete work together and verified learning will appear here.</p>}</section>
    </div>
  </div>;
}

function SkillsPage({ onError }: { onError: (message: string) => void }) {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [selected, setSelected] = useState<Skill | null>(null);
  const [correction, setCorrection] = useState("");
  const [importing, setImporting] = useState(false);
  const [importPath, setImportPath] = useState("");
  const [importReport, setImportReport] = useState<Record<string, unknown> | null>(null);
  const load = useCallback(async () => { const next = (await api<{ skills: Skill[] }>("/api/skills")).skills; setSkills(next); setSelected(current => next.find(item => item.id === current?.id) || next[0] || null); }, []);
  useEffect(() => { void load(); }, [load]);
  const operate = async (operation: string, body: Record<string, unknown> = {}) => { if (!selected) return; try { await api(`/api/skills/${encodeURIComponent(selected.id)}/${operation}`, "POST", body); setCorrection(""); await load(); } catch (reason) { onError(reason instanceof Error ? reason.message : "Skill update failed."); } };
  const inspectImport = async () => { try { setImportReport(await api<Record<string, unknown>>("/api/skills/import/inspect", "POST", { path: importPath })); } catch (reason) { onError(reason instanceof Error ? reason.message : "The portable skill could not be inspected."); } };
  const installImport = async () => { try { await api("/api/skills/import/install", "POST", { path: importPath, bindings: {} }); setImporting(false); setImportPath(""); setImportReport(null); await load(); } catch (reason) { onError(reason instanceof Error ? reason.message : "The portable skill could not be certified."); } };
  return <div className="standard-page"><PageHeader title="Skills" detail="Workflows OMEGA has learned, tested, and kept ready for reuse." action={<button className="button" onClick={() => setImporting(true)}><Import size={15} /> Import skill</button>} />
    {skills.length === 0 ? <EmptyState icon={Sparkles} title="No learned skills yet" detail="Complete a recurring workflow twice. OMEGA will test it before making it available for low-cost reuse." /> : <div className="split-view"><div className="table-wrap"><table><thead><tr><th>Skill</th><th>Status</th><th>Version</th><th>Reliability</th><th>Last used</th><th>Scope</th></tr></thead><tbody>{skills.map(skill => <tr key={`${skill.id}-${skill.version}`} className={selected?.id === skill.id ? "active-row" : ""} onClick={() => setSelected(skill)}><td><strong>{skill.description.split(" (")[0]}</strong></td><td><span className={`state-pill ${skill.state_label.toLowerCase().replace(" ", "-")}`}>{skill.state_label}</span></td><td>v{skill.version}</td><td>{skill.reliability_percent}%</td><td>{time(skill.last_used)}</td><td>{skill.tools.length} tool{skill.tools.length === 1 ? "" : "s"}</td></tr>)}</tbody></table></div>
      {selected && <aside className="detail-panel"><div className="detail-title"><span className="skill-glyph"><Wrench size={16} /></span><div><h2>{selected.description.split(" (")[0]}</h2><span>{selected.state_label} · Version {selected.version}</span></div></div><p>{selected.description}</p><DetailBlock label="Tools" values={selected.tools} /><DetailBlock label="Permissions" values={selected.permissions} /><DetailBlock label="Assumptions" values={(selected.assumptions || []).map(item => item.key)} /><DetailBlock label="Dependencies" values={(selected.dependencies || []).map(item => item.name || item.skill_id || "dependency")} /><DetailBlock label="Composition" values={selected.composition?.expansion || []} /><div className="detail-stat"><span>Portability</span><strong>{selected.portability?.mode || "Portable"}</strong></div><div className="detail-stat"><span>Reliability</span><strong>{selected.reliability_percent}%</strong></div><div className="detail-stat"><span>Successful reuses</span><strong>{selected.uses}</strong></div><label className="field-label" htmlFor="skill-correction">Correct this skill</label><textarea id="skill-correction" className="panel-textarea" value={correction} onChange={event => setCorrection(event.target.value)} placeholder="Describe the corrected behavior" /><button className="button primary wide" disabled={!correction.trim()} onClick={() => void operate("correct", { correction })}>Test and save correction</button><div className="button-grid"><button className="button" onClick={() => void operate("rollback")}>Roll back</button><button className="button" onClick={() => void operate("export")}>Export</button><button className="button danger-text" onClick={() => void operate("disable")}>Pause</button></div></aside>}
    </div>}
    {importing && <div className="modal-backdrop"><section className="modal"><div className="modal-icon"><Import size={20} /></div><h2>Import a portable skill</h2><p>OMEGA will verify its signature and privacy boundary, compare permissions, lock dependencies, resolve local bindings, run a dry-run, and require a target canary before marking it Ready.</p><div className="wizard-steps"><span>1 Inspect</span><span>2 Bind</span><span>3 Test</span><span>4 Ready</span></div><label className="field-label">Portable skill path</label><input className="text-input" value={importPath} onChange={event => { setImportPath(event.target.value); setImportReport(null); }} placeholder="C:\path\skill.omega-skill" />{importReport && <pre>{JSON.stringify(importReport, null, 2)}</pre>}<div className="modal-actions"><button className="button" onClick={() => { setImporting(false); setImportReport(null); }}>Cancel</button>{!importReport ? <button className="button primary" disabled={!importPath.trim()} onClick={() => void inspectImport()}>Inspect safely</button> : <button className="button primary" onClick={() => void installImport()}>Bind, test, and certify</button>}</div></section></div>}
  </div>;
}

function DetailBlock({ label, values }: { label: string; values: string[] }) { return <div className="detail-block"><span>{label}</span><div>{values.length ? values.map(value => <code key={value}>{value}</code>) : <em>None</em>}</div></div>; }

function GoalsPage({ onError }: { onError: (message: string) => void }) {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [nextAction, setNextAction] = useState("");
  const load = useCallback(async () => setGoals((await api<{ goals: Goal[] }>("/api/goals")).goals), []);
  useEffect(() => { void load(); }, [load]);
  const save = async (event: FormEvent) => { event.preventDefault(); try { await api("/api/goals", "POST", { title, next_action: nextAction, state: "active" }); setTitle(""); setNextAction(""); setAdding(false); await load(); } catch (reason) { onError(reason instanceof Error ? reason.message : "Goal could not be saved."); } };
  return <div className="standard-page"><PageHeader title="Goals" detail="Persistent outcomes and the next concrete action for each one." action={<button className="button primary" onClick={() => setAdding(true)}><Plus size={15} /> New goal</button>} />
    {goals.length === 0 ? <EmptyState icon={GoalIcon} title="No active goals" detail="Create a goal to keep long-running work visible across sessions." /> : <div className="list-surface">{goals.map(goal => <div className="goal-row" key={goal.id}><span className={`goal-state ${goal.state}`} /><div><strong>{goal.title}</strong><span>{goal.blocked_reason ? `Blocked: ${goal.blocked_reason}` : goal.next_action || "No next action set"}</span><small>{Object.keys(goal.current_state || {}).length ? `Current state measured · ${Object.keys(goal.desired_state || {}).length ? "desired state defined" : "define desired state"}` : "Current state not measured"}</small></div><div className="goal-deadline">{goal.deadline || "No deadline"}</div><span className={`state-pill ${goal.state === "blocked" ? "needs-review" : "ready"}`}>{goal.state}</span></div>)}</div>}
    {adding && <div className="modal-backdrop"><form className="modal" onSubmit={save}><h2>New goal</h2><label className="field-label">Title</label><input className="text-input" value={title} onChange={event => setTitle(event.target.value)} autoFocus /><label className="field-label">Next action</label><textarea className="panel-textarea" value={nextAction} onChange={event => setNextAction(event.target.value)} /><div className="modal-actions"><button type="button" className="button" onClick={() => setAdding(false)}>Cancel</button><button className="button primary" disabled={!title.trim()}>Save goal</button></div></form></div>}
  </div>;
}

function ActivityPage({ onError }: { onError: (message: string) => void }) {
  const [activity, setActivity] = useState<Activity[]>([]);
  const load = useCallback(async () => { try { setActivity((await api<{ activity: Activity[] }>("/api/activity")).activity); } catch (reason) { onError(reason instanceof Error ? reason.message : "Activity could not be loaded."); } }, [onError]);
  useEffect(() => { void load(); }, [load]);
  return <div className="standard-page"><PageHeader title="Activity" detail="An inspectable local record of actions, permissions, learning, and recovery." action={<button className="button" onClick={load}><RefreshCw size={15} /> Refresh</button>} />
    {activity.length === 0 ? <EmptyState icon={ActivityIcon} title="No activity yet" detail="Actions and changes will appear here." /> : <div className="timeline">{activity.map(item => <div className="timeline-row" key={item.id}><span className={`timeline-dot ${item.status}`} /><div><strong>{item.title}</strong><span>{item.kind.replaceAll("_", " ")} · {time(item.ts)}</span></div><code>{Object.keys(item.detail).length ? JSON.stringify(item.detail) : ""}</code></div>)}</div>}
  </div>;
}

function ConnectionsPage({ status }: { status: Status }) {
  const items = [
    { icon: Bot, title: "Local cortex", detail: `${status.model.model} through ${status.model.provider}`, connected: status.model.installed },
    { icon: FolderLock, title: "Approved folders", detail: `${status.approved_roots.length} folder${status.approved_roots.length === 1 ? "" : "s"} available`, connected: status.approved_roots.length > 0 },
    { icon: HardDrive, title: "Controlled browser", detail: "Microsoft Edge · isolated tool session", connected: true }
  ];
  return <div className="standard-page"><PageHeader title="Connections" detail="Local resources OMEGA can use. External accounts are never connected by default." /><div className="connection-list">{items.map(({ icon: Icon, title, detail, connected }) => <div className="connection-row" key={title}><span className="connection-icon"><Icon size={18} /></span><div><strong>{title}</strong><span>{detail}</span></div><span className={`connection-status ${connected ? "connected" : ""}`}>{connected ? "Connected" : "Not configured"}</span></div>)}</div></div>;
}

function SettingsPage({ status, refresh, onError }: { status: Status; refresh: () => Promise<void>; onError: (message: string) => void }) {
  const [roots, setRoots] = useState(status.approved_roots);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [folder, setFolder] = useState("");
  const [provider, setProvider] = useState(status.model.provider);
  const [model, setModel] = useState(status.model.model);
  const [baseUrl, setBaseUrl] = useState(status.model.provider === "ollama" ? "http://127.0.0.1:11434" : "http://127.0.0.1:8080/v1");
  const [recoveryResult, setRecoveryResult] = useState("");
  const [resetText, setResetText] = useState("");
  const [workInsights, setWorkInsights] = useState(false);
  const load = useCallback(async () => { const data = await api<{ approved_roots: string[]; permissions: Permission[]; work_insights: { enabled: boolean } }>("/api/settings"); setRoots(data.approved_roots); setPermissions(data.permissions); setWorkInsights(data.work_insights.enabled); }, []);
  useEffect(() => { void load(); }, [load]);
  const act = async (work: () => Promise<unknown>) => { try { await work(); await load(); await refresh(); } catch (reason) { onError(reason instanceof Error ? reason.message : "Setting could not be saved."); } };
  return <div className="standard-page settings-page"><PageHeader title="Settings" detail="Local model, privacy boundaries, performance, and recovery controls." />
    <section className="settings-section"><div className="settings-copy"><h2>Local model</h2><p>Choose a compatible local provider. Existing verified skills remain model-independent.</p></div><div className="settings-control"><label className="field-label">Provider</label><select value={provider} onChange={event => { setProvider(event.target.value); setBaseUrl(event.target.value === "ollama" ? "http://127.0.0.1:11434" : "http://127.0.0.1:8080/v1"); }}><option value="ollama">Ollama</option><option value="openai-compatible-local">OpenAI-compatible local server</option></select><label className="field-label">Model</label><input className="text-input" value={model} onChange={event => setModel(event.target.value)} /><label className="field-label">Local endpoint</label><input className="text-input" value={baseUrl} onChange={event => setBaseUrl(event.target.value)} /><button className="button primary" onClick={() => void act(() => api("/api/model/provider", "POST", { provider_id: provider, model, base_url: baseUrl }))}>Save provider</button></div></section>
    <section className="settings-section"><div className="settings-copy"><h2>Approved folders</h2><p>OMEGA cannot access files outside these locations.</p></div><div className="settings-control"><div className="root-list">{roots.map(root => <div key={root}><span>{root}</span><button onClick={() => void act(() => api("/api/roots/remove", "POST", { path: root }))} aria-label={`Remove ${root}`}><X size={14} /></button></div>)}</div><div className="inline-form"><input className="text-input" value={folder} onChange={event => setFolder(event.target.value)} placeholder="Add a folder path" /><button className="button" disabled={!folder.trim()} onClick={() => void act(async () => { await api("/api/roots", "POST", { path: folder.trim() }); setFolder(""); })}><Plus size={15} /> Add</button></div></div></section>
    <section className="settings-section"><div className="settings-copy"><h2>Permissions</h2><p>Scopes are explicit and revocable. High-impact actions still require confirmation.</p></div><div className="settings-control permission-list">{permissions.map(item => <label key={item.scope}><span><strong>{item.scope}</strong><small>{item.standing ? "Standing local authorization" : "Ask for high-impact actions"}</small></span><input type="checkbox" checked={Boolean(item.granted)} onChange={event => void act(() => api("/api/permissions", "POST", { scope: item.scope, granted: event.target.checked, standing: false }))} /></label>)}</div></section>
    <section className="settings-section"><div className="settings-copy"><h2>Privacy</h2><p>Normal operation is local. Telemetry is off and no cloud API is configured.</p></div><div className="privacy-card"><ShieldCheck size={20} /><div><strong>Local-only mode</strong><span>Conversations and learned capabilities stay on this device.</span></div></div></section>
    <section className="settings-section"><div className="settings-copy"><h2>Work insights</h2><p>Optional structured local measurements can identify repeated friction. Shadow mode only creates candidates; it cannot execute or activate anything.</p></div><div className="settings-control permission-list"><label><span><strong>Private shadow mode</strong><small>No raw content, no background model calls, no automatic actions</small></span><input type="checkbox" checked={workInsights} onChange={event => void act(async () => { await api("/api/work-insights", "POST", { enabled: event.target.checked }); setWorkInsights(event.target.checked); })} /></label></div></section>
    <section className="settings-section"><div className="settings-copy"><h2>Recovery</h2><p>Create a restorable local backup, export readable state, or reset personal data.</p>{recoveryResult && <span className="recovery-result">{recoveryResult}</span>}</div><div className="settings-control"><div className="button-grid"><button className="button" onClick={() => void act(async () => { const result = await api<{ path: string }>("/api/recovery/backup", "POST"); setRecoveryResult(`Backup saved to ${result.path}`); })}>Create backup</button><button className="button" onClick={() => void act(async () => { const result = await api<{ path: string }>("/api/recovery/export", "POST"); setRecoveryResult(`Export saved to ${result.path}`); })}>Export state</button></div><label className="field-label">Reset confirmation</label><input className="text-input" value={resetText} onChange={event => setResetText(event.target.value)} placeholder="Type RESET OMEGA" /><button className="button danger-text" disabled={resetText !== "RESET OMEGA"} onClick={() => void act(() => api("/api/recovery/reset", "POST", { confirmation: resetText }))}>Reset personal data</button></div></section>
  </div>;
}

function EmptyState({ icon: Icon, title, detail }: { icon: typeof Sparkles; title: string; detail: string }) { return <div className="empty-state"><Icon size={24} strokeWidth={1.5} /><h2>{title}</h2><p>{detail}</p></div>; }

export default App;
