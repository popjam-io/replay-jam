import { demo } from "./demo";
import type {
  Config,
  ConfigPatch,
  EventData,
  Finding,
  Job,
  Session,
  SessionDetail,
} from "./types";

export const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";
export const REPOSITORY_URL =
  import.meta.env.VITE_REPOSITORY_URL ||
  "https://github.com/popjam-io/replay-jam";
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      detail?: unknown;
    } | null;
    throw new ApiError(
      response.status,
      typeof body?.detail === "string"
        ? body.detail
        : `Request failed (${response.status}).`,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const post = <T>(path: string, body: unknown = {}) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });
const idPath = (id: string) => `/sessions/${encodeURIComponent(id)}`;
export const api = {
  config: async (): Promise<Config> =>
    DEMO_MODE ? demo.config() : request("/config"),
  saveConfig: (body: ConfigPatch) =>
    request<Config>("/config", { method: "PATCH", body: JSON.stringify(body) }),
  login: (token: string) => post("/login", { token }),
  logout: () => post("/logout"),
  sessions: async (): Promise<Session[]> =>
    DEMO_MODE
      ? demo.sessions()
      : (await request<{ sessions: Session[] }>("/sessions")).sessions,
  detail: async (id: string): Promise<SessionDetail> =>
    DEMO_MODE ? demo.detail(id) : request(idPath(id)),
  events: async (id: string): Promise<EventData> =>
    DEMO_MODE ? demo.events(id) : request(`${idPath(id)}/events`),
  findings: async (): Promise<Finding[]> =>
    DEMO_MODE
      ? demo.findings()
      : (await request<{ findings: Finding[] }>("/findings")).findings,
  feedback: async (id: string, verdict: Finding["human_verdict"]) =>
    DEMO_MODE
      ? demo.feedback(id, verdict)
      : post(`/findings/${encodeURIComponent(id)}/feedback`, { verdict }),
  viewed: async (id: string, viewed: boolean) =>
    DEMO_MODE
      ? demo.viewed(id, viewed)
      : post(`${idPath(id)}/viewed`, { viewed }),
  analyze: (id: string) => post<Job>(`${idPath(id)}/analyze`),
  finish: (id: string) => post<Session>(`${idPath(id)}/finish`),
  delete: (id: string) => request<void>(idPath(id), { method: "DELETE" }),
  reset: async () => (DEMO_MODE ? demo.reset() : post("/demo/reset")),
};
