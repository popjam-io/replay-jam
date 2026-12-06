import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCheck,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Code2,
  Copy,
  ExternalLink,
  Eye,
  Github,
  Layers2,
  LoaderCircle,
  LogOut,
  Monitor,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Sparkles,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import { api, ApiError, DEMO_MODE, REPOSITORY_URL } from "./api";
import { demo, demoSessions } from "./demo";
import { clock, issueText, safeUrl } from "./events";
import { Player, type PlayerHandle } from "./Player";
import type { Config, Finding, Session, SessionDetail } from "./types";

const INSTALL =
  "git clone https://github.com/popjam-io/replay-jam.git\ncd replay-jam\n./start.sh";
const SEVERITY = {
  blocks_task: "Blocks the task",
  slows_task: "Slows things down",
  cosmetic: "Visual issue",
};
const STATUS: Record<Session["status"], string> = {
  recording: "Recording",
  ready: "Ready to review",
  queued: "Queued",
  reviewing: "Reviewing",
  reviewed: "Reviewed",
  failed: "Review failed",
};
function message(error: unknown) {
  return error instanceof Error
    ? error.message
    : "Something went wrong. Please try again.";
}
function navigate(path: string) {
  history.pushState(null, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo({ top: 0 });
  const anchor = path.split("#")[1];
  if (anchor)
    requestAnimationFrame(() =>
      document.getElementById(anchor)?.scrollIntoView(),
    );
}
function Link({
  href,
  children,
  className = "",
  ...props
}: {
  href: string;
  children: ReactNode;
  className?: string;
  title?: string;
  "aria-label"?: string;
  "aria-current"?: "page";
}) {
  return (
    <a
      href={href}
      className={className}
      {...props}
      onClick={(event: MouseEvent<HTMLAnchorElement>) => {
        if (
          !href.startsWith("/") ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey ||
          event.button !== 0
        )
          return;
        event.preventDefault();
        navigate(href);
      }}
    >
      {children}
    </a>
  );
}
function useLocation() {
  const [location, setLocation] = useState(
    () => window.location.pathname + window.location.search,
  );
  useEffect(() => {
    const update = () =>
      setLocation(window.location.pathname + window.location.search);
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);
  return location;
}
function useRemote<T>(get: () => Promise<T>, key: string, poll = 0) {
  const fn = useRef(get);
  fn.current = get;
  const [state, setState] = useState<{
    data: T | null;
    error: unknown;
    loading: boolean;
  }>({ data: null, error: null, loading: true });
  useEffect(() => {
    let active = true;
    let pending = false;
    setState((previous) => ({
      data: previous.data,
      error: null,
      loading: previous.data === null,
    }));
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const data = await fn.current();
        if (active) setState({ data, error: null, loading: false });
      } catch (error) {
        if (active)
          setState((previous) => ({ ...previous, error, loading: false }));
      } finally {
        pending = false;
      }
    };
    void load();
    const timer = poll
      ? window.setInterval(() => {
          if (!document.hidden) void load();
        }, poll)
      : undefined;
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [key, poll]);
  return state;
}
function Brand({ small = false }: { small?: boolean }) {
  return (
    <span className={`brand ${small ? "small-brand" : ""}`}>
      <span className="brand-mark" aria-hidden="true">
        <span />
        <Play fill="currentColor" size={19} strokeWidth={0} />
      </span>
      <span>
        Replay <b>Jam</b>
        <span className="brand-period">.</span>
      </span>
    </span>
  );
}
function Credit() {
  return (
    <span>
      Built by{" "}
      <a href="https://github.com/dorukgezici" target="_blank" rel="noreferrer">
        Doruk
      </a>{" "}
      at{" "}
      <a
        href="https://popjam.io/?utm_source=replay-jam&utm_medium=project&utm_campaign=open-source"
        target="_blank"
        rel="noreferrer"
      >
        POPJAM
      </a>
    </span>
  );
}
function Badge({
  children,
  tone = "",
}: {
  children: ReactNode;
  tone?: string;
}) {
  return <span className={`badge ${tone}`}>{children}</span>;
}
function CopyButton({
  value,
  label = "Copy",
  className = "button secondary small",
}: {
  value: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <button
      className={className}
      onClick={() => {
        void navigator.clipboard
          .writeText(value)
          .then(() => {
            setCopied(true);
            setError(false);
            clearTimeout(timer.current);
            timer.current = setTimeout(() => setCopied(false), 2200);
          })
          .catch(() => setError(true));
      }}
      title={
        error ? "Clipboard unavailable. Select and copy the text." : undefined
      }
    >
      {copied ? <Check size={15} /> : <Copy size={15} />}
      {error ? "Select to copy" : copied ? "Copied" : label}
    </button>
  );
}
function Loading({ label = "Loading workspace" }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <LoaderCircle className="spin" size={23} />
      <span>{label}</span>
    </div>
  );
}
function ErrorNotice({ error }: { error: unknown }) {
  return error ? (
    <div className="notice error" role="alert">
      <CircleAlert size={18} />
      <span>{message(error)}</span>
    </div>
  ) : null;
}

export function App() {
  const location = useLocation();
  useEffect(() => {
    if (!DEMO_MODE && location === "/") {
      history.replaceState(null, "", "/app");
      window.dispatchEvent(new PopStateEvent("popstate"));
    }
  }, [location]);
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      {DEMO_MODE && !location.startsWith("/app") ? (
        <Landing />
      ) : (
        <Dashboard location={location} />
      )}
    </>
  );
}

function Landing() {
  const sample = demo.detail(demoSessions[0]!.id);
  const finding = sample.findings[0]!;
  const player = useRef<PlayerHandle>(null);
  const [selected, setSelected] = useState(false);
  return (
    <div className="landing">
      <header className="site-nav">
        <Link href="/" aria-label="Replay Jam home">
          <Brand />
        </Link>
        <nav aria-label="Main navigation">
          <a href="#how-it-works">How it works</a>
          <a href="#install">Self-host</a>
          <a
            href={REPOSITORY_URL}
            className="nav-github"
            target="_blank"
            rel="noreferrer"
          >
            <Github size={17} /> GitHub <ArrowUpRight size={14} />
          </a>
        </nav>
        <Link href="/app" className="button ink small">
          Try the demo <ArrowUpRight size={16} />
        </Link>
      </header>
      <main id="main">
        <section className="hero section-wrap">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="live-dot" /> OPEN SOURCE · MADE FOR BUILDERS
            </div>
            <h1>
              Find where
              <br />
              people get stuck.
              <br />
              <em>Replay the evidence.</em>
            </h1>
            <p className="hero-description">
              A second pair of eyes on your product.
              <br />
              Record sessions, review what went wrong, and jump straight to the
              moment that matters.
            </p>
            <div className="hero-actions">
              <Link href="/app" className="button ink">
                Explore the demo <ArrowUpRight size={18} />
              </Link>
              <a href="#install" className="button text-button">
                Run it yourself <ArrowDown size={16} />
              </a>
            </div>
            <p className="hero-footnote">
              No signup. Synthetic sessions. Real playback.
            </p>
            <p className="hero-credit">
              <Credit />
            </p>
          </div>
          <div className="hero-art" aria-label="Interactive sample session">
            <div className="hero-art-caption">
              <span className="mono">01 / A SECOND LOOK</span>
              <span className="sample-stamp">SAMPLE RECORDING</span>
            </div>
            <div className="hero-player-window">
              <div className="window-bar">
                <span className="window-dots">
                  <i />
                  <i />
                  <i />
                </span>
                <span>brand-profile / save</span>
                <ShieldCheck size={13} />
              </div>
              <Player
                ref={player}
                data={demo.events(sample.id)}
                viewport={sample.viewport}
                compact
                initialTime={finding.t_start_ms + 800}
                findings={sample.findings}
              />
            </div>
            <button
              className={`hero-finding ${selected ? "selected" : ""}`}
              onClick={() => {
                player.current?.seek(finding.t_start_ms + 800);
                setSelected(true);
              }}
            >
              <span className="finding-symbol">
                <CircleAlert size={21} />
              </span>
              <span>
                <span className="finding-mini-label">
                  ONE MOMENT WORTH A LOOK
                </span>
                <strong>Save failed. Nobody told the user.</strong>
                <span className="hero-finding-detail">
                  Two failed requests. No error message.
                </span>
              </span>
              <span className="time-chip">
                0:08 <ArrowUpRight size={13} />
              </span>
            </button>
            <div className="hero-demo-caption">
              <span className="hand-note">
                Click the finding. See for yourself.
              </span>
              <span>Saved illustrative report</span>
            </div>
          </div>
        </section>
        <section
          className="principle-strip section-wrap"
          aria-label="Project principles"
        >
          <span>
            <Code2 size={18} /> Open source
          </span>
          <span>
            <ShieldCheck size={18} /> Your infrastructure
          </span>
          <span>
            <Eye size={18} /> Evidence you can inspect
          </span>
          <span>
            <Layers2 size={18} /> Built with PydanticAI
          </span>
        </section>
        <section id="how-it-works" className="how-section section-wrap">
          <div className="section-heading">
            <div>
              <span className="eyebrow">
                A SHORTER PATH TO “OH, THAT'S WHY.”
              </span>
              <h2>
                Less scrubbing.
                <br />
                <em>More understanding.</em>
              </h2>
            </div>
            <p>
              The recording is the source of truth.
              <br />
              The agent helps you find where to look.
            </p>
          </div>
          <div className="steps">
            <article>
              <span className="step-number">01</span>
              <div className="step-glyph">
                <Radio size={25} />
              </div>
              <h3>Record what happens.</h3>
              <p>
                Add the recorder to your app. Sessions stay on your own
                infrastructure, with text and inputs masked by default.
              </p>
            </article>
            <article>
              <span className="step-number">02</span>
              <div className="step-glyph">
                <Sparkles size={25} />
              </div>
              <h3>Get a useful second look.</h3>
              <p>
                A PydanticAI agent reviews the recording for possible bugs and
                confusing flows. You choose when to run it.
              </p>
            </article>
            <article>
              <span className="step-number">03</span>
              <div className="step-glyph">
                <Play size={25} />
              </div>
              <h3>Check it. Then fix it.</h3>
              <p>
                Click a timestamp, inspect the evidence, and copy an issue. Keep
                the final call in your hands.
              </p>
            </article>
          </div>
        </section>
        <section className="origin-section section-wrap">
          <div className="origin-label">
            <span className="asterisk" aria-hidden="true">
              ✳
            </span>
            <span className="eyebrow">
              FROM OUR WORKBENCH
              <br />
              TO YOURS
            </span>
          </div>
          <div className="origin-statement">
            Built for our own product.
            <br />
            Opened up for yours.
            <footer>
              <Credit />
            </footer>
          </div>
          <p>
            Replay Jam started inside POPJAM. We wanted to spend less time
            finding the interesting sessions and more time making the product
            better. Now you can run the same kind of review loop in your own
            app.
          </p>
        </section>
        <section id="install" className="install-section section-wrap">
          <div>
            <span className="eyebrow">TAKE IT HOME</span>
            <h2>
              Your recordings.
              <br />
              <em>Your workbench.</em>
            </h2>
            <p>
              Run locally with Docker and Docker Compose. Playback works without
              a model key. Add your provider credentials on the server when
              you're ready to review a session.
            </p>
            <a
              href={`${REPOSITORY_URL}#quickstart`}
              target="_blank"
              rel="noreferrer"
              className="text-link"
            >
              Read the setup guide <ArrowUpRight size={17} />
            </a>
          </div>
          <div className="terminal">
            <div className="terminal-heading">
              <span>
                <Terminal size={15} /> Quickstart
              </span>
              <CopyButton value={INSTALL} className="terminal-copy" />
            </div>
            <pre>
              <code>
                <span className="terminal-comment">
                  # Docker + Docker Compose required
                </span>
                {"\n"}
                {INSTALL}
              </code>
            </pre>
            <p>
              The setup script creates a local admin token and prints your
              dashboard login instructions.
            </p>
          </div>
        </section>
        <section className="final-cta section-wrap">
          <span className="eyebrow">START WITH ONE SESSION</span>
          <h2>
            There's a story
            <br />
            <em>behind that click.</em>
          </h2>
          <Link href="/app" className="button ink">
            Find it in the demo <ArrowUpRight size={18} />
          </Link>
        </section>
      </main>
      <footer className="site-footer section-wrap">
        <Link href="/">
          <Brand small />
        </Link>
        <Credit />
        <div>
          <a href={REPOSITORY_URL} target="_blank" rel="noreferrer">
            Source <ArrowUpRight size={13} />
          </a>
          <span>MIT licensed</span>
          <a href="/third-party-notices.txt" target="_blank" rel="noreferrer">
            Licenses
          </a>
        </div>
      </footer>
    </div>
  );
}

function Dashboard({ location }: { location: string }) {
  const [revision, setRevision] = useState(0);
  const config = useRemote(api.config, `config:${revision}`);
  const listings = useRemote(
    async () => {
      const [sessions, findings] = await Promise.all([
        api.sessions(),
        api.findings(),
      ]);
      return { sessions, findings };
    },
    `list:${revision}`,
    DEMO_MODE ? 0 : 4000,
  );
  const path = location.split("?")[0]!;
  const match = /^\/app\/sessions\/([^/]+)$/.exec(path);
  let sessionId: string | null = null;
  try {
    sessionId = match ? decodeURIComponent(match[1]!) : null;
  } catch {
    /* Invalid route falls back to the list. */
  }
  const tab = path.startsWith("/app/settings")
    ? "settings"
    : path.startsWith("/app/sessions")
      ? "sessions"
      : "problems";
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  if (
    (config.error instanceof ApiError && config.error.status === 401) ||
    (listings.error instanceof ApiError && listings.error.status === 401)
  )
    return <Login onSuccess={refresh} />;
  if (!config.data && config.loading) return <Loading />;
  if (!config.data)
    return (
      <main className="connection-error" id="main">
        <Brand />
        <h1>Let's get connected.</h1>
        <ErrorNotice error={config.error} />
        <button className="button ink" onClick={refresh}>
          <RefreshCw size={17} /> Try again
        </button>
      </main>
    );
  const sessions = listings.data?.sessions ?? [];
  const findings = listings.data?.findings ?? [];
  return (
    <div className="workspace">
      <aside className="sidebar">
        <Link href={DEMO_MODE ? "/" : "/app"} aria-label="Replay Jam home">
          <Brand small />
        </Link>
        <div className="workspace-switch">
          <span className="workspace-avatar">RJ</span>
          <div>
            <strong>
              {DEMO_MODE ? "Sample workspace" : config.data.project.name}
            </strong>
            <span>
              {DEMO_MODE ? "Interactive demo" : "Self-hosted workspace"}
            </span>
          </div>
        </div>
        <div className="sidebar-label">WORKBENCH</div>
        <nav aria-label="Workspace">
          <Link
            href="/app"
            aria-label="Problems"
            aria-current={tab === "problems" ? "page" : undefined}
            className={tab === "problems" ? "active" : ""}
          >
            <Layers2 size={18} />
            <span>Problems</span>
            <span className="nav-count">{findings.length}</span>
          </Link>
          <Link
            href="/app/sessions"
            aria-label="Sessions"
            aria-current={tab === "sessions" ? "page" : undefined}
            className={tab === "sessions" ? "active" : ""}
          >
            <Play size={18} />
            <span>Sessions</span>
            <span className="nav-count">{sessions.length}</span>
          </Link>
          <Link
            href="/app/settings"
            aria-label="Settings"
            aria-current={tab === "settings" ? "page" : undefined}
            className={tab === "settings" ? "active" : ""}
          >
            <Settings2 size={18} />
            <span>Settings</span>
          </Link>
        </nav>
        <div className="sidebar-bottom">
          {DEMO_MODE ? (
            <div className="selfhost-card">
              <span className="tiny-asterisk">✳</span>
              <strong>Make it your own.</strong>
              <p>Bring the workbench to your app.</p>
              <Link href="/#install">
                Run Replay Jam <ArrowUpRight size={15} />
              </Link>
            </div>
          ) : (
            <button
              className="sidebar-logout"
              onClick={() => {
                void api.logout().then(refresh);
              }}
            >
              <LogOut size={15} /> Sign out
            </button>
          )}
          <a
            className="sidebar-source"
            href={REPOSITORY_URL}
            target="_blank"
            rel="noreferrer"
          >
            <Github size={16} /> View source <ArrowUpRight size={13} />
          </a>
          <div className="sidebar-credit">
            <Credit />
          </div>
        </div>
      </aside>
      <div className="workspace-body">
        <header className="workspace-topbar">
          <div>
            <span className="breadcrumb-root">Workbench</span>
            <ChevronRight size={13} />
            <span>
              {sessionId
                ? "Session review"
                : tab[0]!.toUpperCase() + tab.slice(1)}
            </span>
          </div>
          <span className="workspace-state">
            <span className={DEMO_MODE ? "coral-dot" : "live-dot"} />
            {DEMO_MODE ? "Demo workspace" : "Your infrastructure"}
          </span>
        </header>
        {DEMO_MODE && (
          <div className="demo-banner">
            <span>
              <CircleAlert size={15} />
              <strong>Synthetic demo.</strong> Saved illustrative findings, not
              a live AI run. No visitor recording.
            </span>
            <Link href="/#install">
              Self-host <ArrowUpRight size={14} />
            </Link>
          </div>
        )}
        <main id="main" className="workspace-content">
          <ErrorNotice error={config.error || listings.error} />
          {sessionId ? (
            <SessionView
              key={sessionId}
              id={sessionId}
              location={location}
              sessions={sessions}
              config={config.data}
              onChange={refresh}
            />
          ) : tab === "settings" ? (
            <Settings
              config={config.data}
              sessions={sessions}
              onChange={refresh}
            />
          ) : tab === "sessions" ? (
            <Sessions sessions={sessions} loading={listings.loading} />
          ) : (
            <Problems
              findings={findings}
              sessions={sessions}
              loading={listings.loading}
            />
          )}
        </main>
      </div>
    </div>
  );
}

function Login({ onSuccess }: { onSuccess: () => void }) {
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(token);
      setToken("");
      onSuccess();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main id="main" className="login-page">
      <Link href="/">
        <Brand />
      </Link>
      <div className="login-card">
        <span className="eyebrow">YOUR WORKBENCH</span>
        <h1>Welcome back.</h1>
        <p>
          Enter the admin token printed by the setup script to open your private
          dashboard.
        </p>
        <form onSubmit={submit}>
          <label htmlFor="admin-token">Admin token</label>
          <input
            id="admin-token"
            type="password"
            autoComplete="current-password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            required
            autoFocus
          />
          <ErrorNotice error={error} />
          <button
            type="submit"
            className="button ink"
            disabled={busy || !token.trim()}
          >
            {busy ? (
              <LoaderCircle size={17} className="spin" />
            ) : (
              <ArrowRight size={17} />
            )}{" "}
            Open workspace
          </button>
        </form>
        <p className="subtle">
          The token is exchanged for a secure session cookie. It is never stored
          in your browser's local storage.
        </p>
      </div>
      <div className="login-credit">
        <Credit />
      </div>
    </main>
  );
}

function Problems({
  findings,
  sessions,
  loading,
}: {
  findings: Finding[];
  sessions: Session[];
  loading: boolean;
}) {
  const [filter, setFilter] = useState("all");
  const visible = findings.filter(
    (finding) =>
      filter === "all" ||
      (filter === "unreviewed"
        ? !finding.human_verdict
        : finding.severity === "blocks_task"),
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">THE USEFUL PART</span>
          <h1>
            Worth a second look<span className="coral-period">.</span>
          </h1>
          <p>Start with a finding. Follow it back to what happened.</p>
        </div>
        <Link href="/app/sessions" className="button secondary small">
          Browse sessions <ArrowRight size={16} />
        </Link>
      </div>
      <div className="stat-row">
        <div>
          <span>Findings to inspect</span>
          <strong>
            {findings.length.toString().padStart(2, "0")}
            <span className="stat-dot coral" />
          </strong>
        </div>
        <div>
          <span>Sessions reviewed</span>
          <strong>
            {sessions
              .filter((s) => s.status === "reviewed")
              .length.toString()
              .padStart(2, "0")}
            <span className="stat-dot sage" />
          </strong>
        </div>
        <div>
          <span>Needs your verdict</span>
          <strong>
            {findings
              .filter((f) => !f.human_verdict)
              .length.toString()
              .padStart(2, "0")}
            <span className="stat-dot ink-dot" />
          </strong>
        </div>
      </div>
      <div className="list-toolbar">
        <div className="segmented" aria-label="Filter findings">
          {[
            ["all", "All findings"],
            ["unreviewed", "Needs review"],
            ["blocking", "Blocks a task"],
          ].map(([value, label]) => (
            <button
              key={value}
              aria-pressed={filter === value}
              onClick={() => setFilter(value!)}
              className={filter === value ? "selected" : ""}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="list-count">
          {visible.length} {visible.length === 1 ? "finding" : "findings"}
        </span>
      </div>
      {loading ? (
        <Loading label="Finding the interesting moments" />
      ) : visible.length === 0 ? (
        <Empty
          title={
            findings.length
              ? "Nothing in this view."
              : "Your first finding starts with a session."
          }
          description={
            findings.length
              ? "Try another filter to see more findings."
              : "Connect your site, record a visit, then ask the agent to take a look."
          }
          action={
            <Link href="/app/settings" className="button ink small">
              Connect your site <ArrowRight size={15} />
            </Link>
          }
        />
      ) : (
        <div className="problem-list">
          {visible.map((finding, i) => (
            <Link
              key={finding.id}
              href={`/app/sessions/${finding.session_id}?t=${finding.t_start_ms / 1000}`}
              className="problem-card"
            >
              <div className="problem-index">
                {String(i + 1).padStart(2, "0")}
              </div>
              <div className="problem-main">
                <div className="problem-meta">
                  <Badge
                    tone={
                      finding.severity === "blocks_task" ? "coral" : "neutral"
                    }
                  >
                    <span className="badge-dot" />
                    {SEVERITY[finding.severity]}
                  </Badge>
                  {finding.human_verdict && (
                    <span className="verdict-label">
                      {finding.human_verdict === "useful" ? (
                        <ThumbsUp size={12} />
                      ) : (
                        <ThumbsDown size={12} />
                      )}
                      {finding.human_verdict}
                    </span>
                  )}
                </div>
                <h2>{finding.title}</h2>
                <p>{finding.what_happened}</p>
                <div className="problem-footer">
                  <span>
                    <Monitor size={13} />
                    {finding.route}
                  </span>
                  <span>
                    {sessions.find((s) => s.id === finding.session_id)?.is_demo
                      ? "Synthetic session"
                      : "Recorded session"}
                  </span>
                </div>
              </div>
              <div className="problem-action">
                <span className="time-chip">
                  <Play size={12} fill="currentColor" />
                  {clock(finding.t_start_ms)}
                </span>
                <ArrowUpRight size={21} />
              </div>
            </Link>
          ))}
        </div>
      )}
      <div className="quiet-note">
        <ShieldCheck size={15} /> Findings are suggestions. The recording helps
        you decide.
      </div>
    </>
  );
}

function Sessions({
  sessions,
  loading,
}: {
  sessions: Session[];
  loading: boolean;
}) {
  const [filter, setFilter] = useState("all");
  const visible = sessions.filter(
    (session) =>
      filter === "all" ||
      (filter === "new" ? !session.viewed : session.finding_count > 0),
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">THE WHOLE PICTURE</span>
          <h1>
            Every session, a story<span className="coral-period">.</span>
          </h1>
          <p>New recordings appear here, including your first test visit.</p>
        </div>
        <Link href="/app/settings" className="button ink small">
          <Plus size={16} /> Connect a site
        </Link>
      </div>
      <div className="list-toolbar">
        <div className="segmented" aria-label="Filter sessions">
          {[
            ["all", "All sessions"],
            ["new", "New to you"],
            ["findings", "With findings"],
          ].map(([value, label]) => (
            <button
              key={value}
              onClick={() => setFilter(value!)}
              aria-pressed={filter === value}
              className={filter === value ? "selected" : ""}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="list-count">{visible.length} sessions</span>
      </div>
      {loading ? (
        <Loading label="Loading recordings" />
      ) : visible.length === 0 ? (
        <Empty
          title="No sessions here yet."
          description="Connect your app in Settings. Your first test visit will appear automatically."
          action={
            <Link href="/app/settings" className="button ink small">
              Set up recording <ArrowRight size={15} />
            </Link>
          }
        />
      ) : (
        <div className="sessions-table">
          <div className="sessions-table-head">
            <span>SESSION</span>
            <span>DURATION</span>
            <span>STATUS</span>
            <span>FINDINGS</span>
            <span />
          </div>
          {visible.map((session) => (
            <Link
              key={session.id}
              href={`/app/sessions/${session.id}`}
              className="session-row"
            >
              <div className="session-title">
                <span
                  className={`session-icon ${session.viewed ? "viewed" : ""}`}
                >
                  <Monitor size={18} />
                </span>
                <div>
                  <strong>{session.title || "Untitled session"}</strong>
                  <span>
                    {safeUrl(session.url)} {session.is_demo && "· Synthetic"}
                  </span>
                </div>
                {!session.viewed && (
                  <span className="unread-dot" aria-label="New to you" />
                )}
              </div>
              <span className="session-duration mono">
                {clock(session.duration_ms)}
              </span>
              <span>
                <Badge
                  tone={
                    session.status === "reviewed"
                      ? "sage"
                      : session.status === "failed"
                        ? "coral"
                        : "neutral"
                  }
                >
                  {session.status === "recording" && (
                    <span className="live-dot" />
                  )}
                  {STATUS[session.status]}
                </Badge>
              </span>
              <span
                className={`finding-count ${session.finding_count ? "has-findings" : ""}`}
              >
                {session.finding_count || <Check size={14} />}
              </span>
              <ChevronRight size={17} />
            </Link>
          ))}
        </div>
      )}
      <div className="quiet-note">
        <Radio size={15} />
        {DEMO_MODE
          ? "These three sessions were recorded on a synthetic test app."
          : "This list refreshes automatically while the page is open."}
      </div>
    </>
  );
}

function Empty({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">
        <Layers2 size={26} />
      </span>
      <h2>{title}</h2>
      <p>{description}</p>
      {action}
    </div>
  );
}

function SessionView({
  id,
  location,
  sessions,
  config,
  onChange,
}: {
  id: string;
  location: string;
  sessions: Session[];
  config: Config;
  onChange: () => void;
}) {
  const [revision, setRevision] = useState(0);
  const detail = useRemote(
    () => api.detail(id),
    `${id}:${revision}`,
    DEMO_MODE ? 0 : 3000,
  );
  const events = useRemote(
    () => api.events(id),
    `events:${id}:${detail.data?.event_count ?? 0}`,
  );
  const player = useRef<PlayerHandle>(null);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [selectedFinding, setSelectedFinding] = useState<string | null>(null);
  const initialTime = Math.max(
    0,
    Number(new URLSearchParams(location.split("?")[1] ?? "").get("t")) * 1000 ||
      0,
  );
  const refresh = useCallback(() => {
    setRevision((value) => value + 1);
    onChange();
  }, [onChange]);
  useEffect(() => {
    void api
      .viewed(id, true)
      .then(onChange)
      .catch(() => undefined);
  }, [id, onChange]);
  const act = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      setNotice(success);
      refresh();
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };
  if (detail.loading) return <Loading label="Opening session" />;
  if (!detail.data)
    return (
      <>
        <Link href="/app/sessions" className="back-link">
          <ArrowLeft size={15} /> Back to sessions
        </Link>
        <ErrorNotice error={detail.error} />
      </>
    );
  const session = detail.data;
  const position = sessions.findIndex((item) => item.id === id);
  const previous = sessions[position - 1];
  const next = sessions[position + 1];
  const running =
    session.job?.status === "queued" || session.job?.status === "running";
  const jump = (time: number, findingId?: string) => {
    player.current?.seek(time);
    if (findingId) setSelectedFinding(findingId);
    if (window.innerWidth < 1000)
      document.querySelector(".review-stage")?.scrollIntoView({
        behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
        block: "start",
      });
  };
  return (
    <>
      <div className="session-nav">
        <Link href="/app/sessions" className="back-link">
          <ArrowLeft size={15} /> All sessions
        </Link>
        <div>
          <span>
            {position + 1} of {sessions.length}
          </span>
          {previous ? (
            <Link
              href={`/app/sessions/${previous.id}`}
              className="icon-button"
              aria-label="Previous session"
            >
              <ChevronLeft size={18} />
            </Link>
          ) : (
            <button
              className="icon-button"
              aria-label="Previous session"
              disabled
            >
              <ChevronLeft size={18} />
            </button>
          )}
          {next ? (
            <Link
              href={`/app/sessions/${next.id}`}
              className="button secondary small"
            >
              Next <ArrowRight size={14} />
            </Link>
          ) : (
            <button className="button secondary small" disabled>
              Next <ArrowRight size={14} />
            </button>
          )}
        </div>
      </div>
      <div className="page-heading session-heading">
        <div>
          <div className="session-meta">
            <Badge tone={session.is_demo ? "sand" : "sage"}>
              {session.is_demo ? "Synthetic session" : STATUS[session.status]}
            </Badge>
            <span>
              <Monitor size={13} />
              {session.viewport.width} × {session.viewport.height}
            </span>
            <span>{clock(session.duration_ms)}</span>
          </div>
          <h1>{session.title || "Recorded session"}</h1>
          <p className="mono route-name">{safeUrl(session.url)}</p>
        </div>
        {!DEMO_MODE && (
          <button
            className="button ink small"
            disabled={busy || running || !config.model_configured}
            title={
              !config.model_configured
                ? "Configure a model key on your server first. See Settings."
                : undefined
            }
            onClick={() =>
              void act(
                () => api.analyze(id),
                "Review queued. The report will appear here.",
              )
            }
          >
            <Sparkles size={16} />
            {running
              ? "Review in progress"
              : session.report
                ? "Review again"
                : "Analyze session"}
          </button>
        )}
      </div>
      <ErrorNotice error={detail.error || events.error || actionError} />
      {notice && (
        <div className="notice success" role="status">
          <CircleCheck size={17} />
          {notice}
          <button
            className="icon-button"
            aria-label="Dismiss message"
            onClick={() => setNotice("")}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {running && (
        <div className="notice">
          <LoaderCircle className="spin" size={18} />
          <span>
            <strong>The agent is reviewing this session.</strong>{" "}
            {session.job?.stage || "Waiting for an available worker."} This page
            updates automatically.
          </span>
        </div>
      )}
      {session.job?.status === "failed" && (
        <div className="notice error">
          <CircleAlert size={18} />
          <span>
            <strong>The review did not finish.</strong> {session.job.error}
          </span>
        </div>
      )}
      <div className="review-grid">
        <section className="review-stage" aria-label="Session recording">
          {events.data ? (
            <Player
              key={id}
              ref={player}
              data={events.data}
              viewport={session.viewport}
              findings={session.findings}
              initialTime={initialTime}
            />
          ) : (
            <Loading label="Loading the recording" />
          )}
          <div className="recording-under">
            <span>
              <ShieldCheck size={13} /> Sandboxed playback
            </span>
            <span>{session.event_count} recorded events</span>
          </div>
          {session.report && (
            <div className="session-summary">
              <div className="summary-label">
                <Sparkles size={15} />
                {session.report.is_demo
                  ? "SAVED EXAMPLE REPORT"
                  : "REVIEW SUMMARY"}
              </div>
              <p>
                {session.report.summary.replace(
                  /^Illustrative saved report:\s*/i,
                  "",
                )}
              </p>
              <div>
                <Badge
                  tone={
                    session.report.outcome === "completed" ? "sage" : "neutral"
                  }
                >
                  {session.report.outcome.replaceAll("_", " ")}
                </Badge>
                {session.report.is_demo ? (
                  <span className="subtle">
                    Hand-authored to illustrate the review experience.
                  </span>
                ) : (
                  <span className="subtle">
                    {session.report.model}
                    {session.report.cost_usd !== null
                      ? ` · $${session.report.cost_usd.toFixed(3)}`
                      : ""}
                  </span>
                )}
              </div>
              <details>
                <summary>
                  Evidence and limitations <ChevronRight size={13} />
                </summary>
                <p>{session.report.confidence_reason}</p>
                <ul>
                  {session.report.coverage.limits.map((limit, index) => (
                    <li key={index}>{limit}</li>
                  ))}
                </ul>
                <p>
                  External media is blocked in this player. Some images or fonts
                  may differ from the original page.
                </p>
              </details>
            </div>
          )}
          <details className="timeline-panel">
            <summary>
              Session timeline <span>{session.timeline.length} events</span>
              <ChevronRight size={15} />
            </summary>
            <div>
              {session.timeline.map((item, index) => (
                <button key={index} onClick={() => jump(item.t_ms)}>
                  <span className="mono">{clock(item.t_ms)}</span>
                  <span className={`event-kind ${item.kind}`}>{item.kind}</span>
                  <span>{item.text}</span>
                </button>
              ))}
            </div>
          </details>
        </section>
        <aside className="findings-panel">
          <div className="findings-panel-heading">
            <h2>What needs a look</h2>
            <span>{session.findings.length}</span>
          </div>
          <p className="findings-hint">
            Click a timestamp to check the recording.
          </p>
          {session.findings.length ? (
            session.findings.map((finding) => (
              <FindingCard
                key={finding.id}
                finding={finding}
                selected={selectedFinding === finding.id}
                onSeek={() => jump(finding.t_start_ms, finding.id)}
                onFeedback={async (verdict) => {
                  await api.feedback(finding.id, verdict);
                  refresh();
                }}
              />
            ))
          ) : (
            <div className="no-findings">
              <CheckCheck size={27} />
              <h3>
                {session.report
                  ? "No findings in this review."
                  : "Ready for a second look."}
              </h3>
              <p>
                {session.report
                  ? "You can still play the recording and inspect the timeline."
                  : config.model_configured
                    ? "Ask the agent to analyze this session when you are ready."
                    : "Playback is ready. Add a model key on your server to enable analysis."}
              </p>
              {!config.model_configured && !DEMO_MODE && (
                <Link href="/app/settings" className="text-link">
                  Model setup <ArrowUpRight size={14} />
                </Link>
              )}
            </div>
          )}
          <div className="review-rule">
            <Eye size={16} />
            <p>
              A finding is a place to investigate. You decide whether it's a
              problem.
            </p>
          </div>
        </aside>
      </div>
      {!DEMO_MODE && (
        <div className="session-maintenance">
          {session.status === "recording" && (
            <button
              className="button secondary small"
              disabled={busy}
              onClick={() =>
                void act(() => api.finish(id), "Recording marked ready.")
              }
            >
              <Check size={14} /> Finish recording
            </button>
          )}
          {deleteConfirm ? (
            <div className="delete-confirm">
              <span>Delete this session and its recordings?</span>
              <button
                className="button danger small"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void api
                    .delete(id)
                    .then(() => {
                      onChange();
                      navigate("/app/sessions");
                    })
                    .catch((error) => {
                      setActionError(error);
                      setBusy(false);
                    });
                }}
              >
                Delete session
              </button>
              <button
                className="button secondary small"
                onClick={() => setDeleteConfirm(false)}
              >
                Keep it
              </button>
            </div>
          ) : (
            <button
              className="text-button muted"
              onClick={() => setDeleteConfirm(true)}
            >
              <Trash2 size={14} /> Delete session
            </button>
          )}
        </div>
      )}
    </>
  );
}

function FindingCard({
  finding,
  selected,
  onSeek,
  onFeedback,
}: {
  finding: Finding;
  selected: boolean;
  onSeek: () => void;
  onFeedback: (verdict: Finding["human_verdict"]) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const link = `${window.location.origin}/app/sessions/${finding.session_id}?t=${finding.t_start_ms / 1000}`;
  const vote = async (value: Finding["human_verdict"]) => {
    setBusy(true);
    setError(null);
    try {
      await onFeedback(finding.human_verdict === value ? null : value);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className={`finding-card ${selected ? "selected" : ""}`}>
      <div className="finding-card-top">
        <Badge tone={finding.severity === "blocks_task" ? "coral" : "sand"}>
          <span className="badge-dot" />
          {SEVERITY[finding.severity]}
        </Badge>
        <button
          className="time-chip"
          onClick={onSeek}
          aria-label={`Jump to ${clock(finding.t_start_ms)}: ${finding.title}`}
        >
          <Play size={12} fill="currentColor" />
          {clock(finding.t_start_ms)}
          <ArrowUpRight size={12} />
        </button>
      </div>
      <h3>{finding.title}</h3>
      <p>{finding.what_happened}</p>
      <div className="finding-evidence">
        <span className="small-label">THE EVIDENCE</span>
        {finding.evidence.map((item, index) => (
          <div key={index}>
            <span className="evidence-dot" />
            <span>{item.note}</span>
          </div>
        ))}
      </div>
      {finding.repro_steps.length > 0 && (
        <details>
          <summary>
            Steps to reproduce <ChevronRight size={13} />
          </summary>
          <ol>
            {finding.repro_steps.map((step, index) => (
              <li key={index}>{step}</li>
            ))}
          </ol>
        </details>
      )}
      <div className="finding-vote">
        <span>Useful finding?</span>
        <div>
          <button
            aria-pressed={finding.human_verdict === "useful"}
            className={`icon-button ${finding.human_verdict === "useful" ? "voted" : ""}`}
            aria-label="Mark finding useful"
            disabled={busy}
            onClick={() => void vote("useful")}
          >
            <ThumbsUp size={15} />
          </button>
          <button
            aria-pressed={finding.human_verdict === "incorrect"}
            className={`icon-button ${finding.human_verdict === "incorrect" ? "voted" : ""}`}
            aria-label="Mark finding incorrect"
            disabled={busy}
            onClick={() => void vote("incorrect")}
          >
            <ThumbsDown size={15} />
          </button>
        </div>
      </div>
      <ErrorNotice error={error} />
      <CopyButton
        value={issueText(finding, link)}
        label="Copy issue with evidence"
        className="button secondary copy-issue"
      />
    </article>
  );
}

function Settings({
  config,
  sessions,
  onChange,
}: {
  config: Config;
  sessions: Session[];
  onChange: () => void;
}) {
  const [name, setName] = useState(config.project.name);
  const [origins, setOrigins] = useState(
    config.project.allowed_origins.join("\n"),
  );
  const [retention, setRetention] = useState(config.retention_days);
  const [limit, setLimit] = useState(config.daily_review_limit);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const endpoint = config.public_url || window.location.origin;
  const attribute = (value: string) =>
    value
      .replaceAll("&", "&amp;")
      .replaceAll('"', "&quot;")
      .replaceAll("<", "&lt;");
  const snippet = `<script\n  src="${attribute(endpoint)}/recorder.js"\n  data-endpoint="${attribute(endpoint)}"\n  data-project-key="${attribute(config.project.capture_key)}"\n  defer\n></script>`;
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const allowed = origins
        .split(/[\n,]/)
        .map((value) => value.trim())
        .filter(Boolean)
        .map((value) => {
          const url = new URL(value);
          if (
            !["http:", "https:"].includes(url.protocol) ||
            (url.pathname !== "/" && url.pathname !== "") ||
            url.search ||
            url.hash ||
            url.username ||
            url.password
          )
            throw new Error(
              "Use origins such as https://app.example.com, without paths or credentials.",
            );
          return url.origin;
        });
      await api.saveConfig({
        name: name.trim(),
        allowed_origins: [...new Set(allowed)],
        retention_days: retention,
        daily_review_limit: limit,
      });
      setSaved(true);
      onChange();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  };
  const realSessions = sessions.filter((session) => !session.is_demo);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">MAKE YOURSELF AT HOME</span>
          <h1>
            Your workbench<span className="coral-period">.</span>
          </h1>
          <p>
            {DEMO_MODE
              ? "See how a self-hosted workspace connects to your app."
              : "Connect your site, then choose how much to keep and review."}
          </p>
        </div>
      </div>
      {DEMO_MODE && (
        <div className="settings-demo">
          <div>
            <strong>This is a sample workspace.</strong>
            <p>
              Self-host Replay Jam to connect your own site. This public demo
              never records visitors.
            </p>
          </div>
          <Link href="/#install" className="button ink small">
            Get the quickstart <ArrowUpRight size={16} />
          </Link>
        </div>
      )}
      <div className="settings-grid">
        <div>
          <form onSubmit={save} className="settings-card">
            <div className="settings-card-heading">
              <span className="setting-number">01</span>
              <div>
                <h2>Connect your site</h2>
                <p>Only these site origins can send recordings.</p>
              </div>
            </div>
            <label htmlFor="project-name">Workspace name</label>
            <input
              id="project-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={100}
              required
              disabled={DEMO_MODE}
            />
            <label htmlFor="site-origins">Allowed site origins</label>
            <textarea
              id="site-origins"
              value={origins}
              onChange={(event) => setOrigins(event.target.value)}
              placeholder={"https://app.example.com\nhttp://localhost:3000"}
              rows={3}
              disabled={DEMO_MODE}
            />
            <p className="field-hint">
              One origin per line. Include the port for local development.
            </p>
            <div className="form-two">
              <div>
                <label htmlFor="retention">Keep recordings for</label>
                <div className="input-unit">
                  <input
                    id="retention"
                    type="number"
                    min={1}
                    max={365}
                    value={retention}
                    onChange={(event) =>
                      setRetention(Number(event.target.value))
                    }
                    disabled={DEMO_MODE}
                  />
                  <span>days</span>
                </div>
              </div>
              <div>
                <label htmlFor="review-limit">Daily review limit</label>
                <div className="input-unit">
                  <input
                    id="review-limit"
                    type="number"
                    min={1}
                    max={1000}
                    value={limit}
                    onChange={(event) => setLimit(Number(event.target.value))}
                    disabled={DEMO_MODE}
                  />
                  <span>sessions</span>
                </div>
              </div>
            </div>
            <ErrorNotice error={error} />
            <div className="settings-save">
              <button
                className="button ink small"
                type="submit"
                disabled={DEMO_MODE || busy}
              >
                {busy ? (
                  <LoaderCircle className="spin" size={15} />
                ) : (
                  <Check size={15} />
                )}{" "}
                Save settings
              </button>
              {saved && <span role="status">Settings saved.</span>}
            </div>
          </form>
          <section className="settings-card">
            <div className="settings-card-heading">
              <span className="setting-number">02</span>
              <div>
                <h2>Add the recorder</h2>
                <p>Place this snippet in your app's HTML.</p>
              </div>
            </div>
            {DEMO_MODE ? (
              <div className="sample-code-note">
                Your self-hosted workspace generates this snippet with its own
                address and public capture key.
              </div>
            ) : null}
            <div className="code-block">
              <div>
                <span>HTML</span>
                <CopyButton
                  value={
                    DEMO_MODE
                      ? "<!-- Your recorder snippet appears in your self-hosted workspace. -->"
                      : snippet
                  }
                />
              </div>
              <pre>
                <code>
                  {DEMO_MODE
                    ? '<script\n  src="https://your-replay-host/recorder.js"\n  data-endpoint="https://your-replay-host"\n  data-project-key="your-public-capture-key"\n  defer\n></script>'
                    : snippet}
                </code>
              </pre>
            </div>
            <p className="field-hint">
              Text and input values are masked by default. Apply{" "}
              <code>data-replay-block</code> to any element that should never be
              recorded. Start recording only after any consent your app
              requires.
            </p>
            <div
              className={`capture-status ${realSessions.length ? "connected" : ""}`}
            >
              <Radio size={18} />
              <div>
                <strong>
                  {DEMO_MODE
                    ? "No live recording in this demo"
                    : realSessions.length
                      ? `${realSessions.length} ${realSessions.length === 1 ? "session" : "sessions"} received`
                      : "Waiting for your first session"}
                </strong>
                <p>
                  {DEMO_MODE
                    ? "The examples were made on a synthetic test app."
                    : realSessions.length
                      ? "Open Sessions to play your recording."
                      : "Visit your app after adding the snippet. Keep this page open."}
                </p>
              </div>
              {realSessions.length > 0 && (
                <Link
                  href="/app/sessions"
                  className="icon-button"
                  aria-label="Open sessions"
                >
                  <ArrowRight size={18} />
                </Link>
              )}
            </div>
          </section>
        </div>
        <aside>
          <section className="settings-card model-card">
            <div className="settings-card-heading">
              <span className="setting-number">03</span>
              <div>
                <h2>Give it a second look</h2>
                <p>Configure the reviewer on your server.</p>
              </div>
            </div>
            <Badge tone={config.model_configured ? "sage" : "sand"}>
              {config.model_configured
                ? "Model configured"
                : "Playback works without a key"}
            </Badge>
            <p>
              Model credentials stay in your server environment. They never go
              into the recorder or a dashboard form.
            </p>
            <a
              href={`${REPOSITORY_URL}#model-setup`}
              target="_blank"
              rel="noreferrer"
              className="text-link"
            >
              Model setup instructions <ArrowUpRight size={15} />
            </a>
            {config.model_configured && (
              <p className="model-name mono">{config.model}</p>
            )}
            <hr />
            <span className="small-label">YOU CONTROL THE REVIEW</span>
            <p>
              Analysis is an explicit action. Your configured provider receives
              session evidence when you ask the agent to review it.
            </p>
          </section>
          <section className="privacy-note">
            <ShieldCheck size={23} />
            <h3>A private place to look.</h3>
            <p>
              Your dashboard requires an admin token. The recorder's public
              capture key can send sessions, but cannot read them.
            </p>
            <p>No model keys in the browser. No automatic product telemetry.</p>
            {!DEMO_MODE && (
              <button
                className="button secondary small"
                style={{ marginTop: 18 }}
                onClick={() => {
                  void api.logout().then(onChange).catch(setError);
                }}
              >
                <LogOut size={14} /> Sign out of this browser
              </button>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
