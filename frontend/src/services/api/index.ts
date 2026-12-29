import type { ProjectInput } from "@/types";
import type { FileDownload, ProgressListener, Services } from "../contracts";
import { ServiceError, type ServiceErrorCode } from "../errors";

const CODES: readonly string[] = [
  "not_found",
  "unauthenticated",
  "forbidden",
  "invalid",
  "unavailable",
  "unknown",
] satisfies ServiceErrorCode[];

/** The FastAPI backend at `baseUrl`, such as "http://localhost:8000/api/v1". */
export function createApiServices(baseUrl: string): Services {
  async function send(method: string, path: string, body?: unknown): Promise<Response> {
    let response: Response;
    try {
      response = await fetch(baseUrl + path, {
        method,
        credentials: "include",
        headers: body === undefined ? undefined : { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw noAnswer();
    }
    if (!response.ok) throw toError(await response.text().catch(() => ""));
    return response;
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await send(method, path, body);
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  async function download(path: string): Promise<FileDownload> {
    const response = await send("GET", path);
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const name = /filename\*=UTF-8''([^;]+)/.exec(disposition);
    return {
      filename: name ? decodeURIComponent(name[1]) : "download",
      content: await response.blob(),
    };
  }

  /** Uses XMLHttpRequest, because `fetch` can't report upload progress in every browser. */
  function upload<T>(
    path: string,
    fields: Record<string, string | File>,
    onProgress: ProgressListener,
  ): Promise<T> {
    const form = new FormData();
    for (const [name, value] of Object.entries(fields)) form.append(name, value);
    return new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", baseUrl + path);
      request.withCredentials = true;
      request.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress(event.loaded / event.total);
      };
      request.onload = () => {
        if (request.status < 200 || request.status > 299) {
          return reject(toError(request.responseText));
        }
        onProgress(1);
        resolve(JSON.parse(request.responseText) as T);
      };
      request.onerror = () => reject(noAnswer());
      request.send(form);
    });
  }

  const project = (id: string) => `/projects/${part(id)}`;
  const document = (projectId: string, id: string) =>
    `${project(projectId)}/documents/${part(id)}`;
  const version = (s: { projectId: string; datasetId: string; version: number }) =>
    `${project(s.projectId)}/datasets/${part(s.datasetId)}/versions/${s.version}`;
  const run = (projectId: string, id: string) =>
    `${project(projectId)}/validation-runs/${part(id)}`;

  return {
    auth: {
      available: true,
      signIn: ({ email, password }) => request("POST", "/auth/sign-in", { email, password }),
      signUp: ({ name, email, password, termsVersion }) =>
        request("POST", "/auth/sign-up", { name, email, password, termsVersion }),
      signOut: () => request("POST", "/auth/sign-out"),
      requestPasswordReset: (email) => request("POST", "/auth/request-password-reset", { email }),
      resendVerification: (email) => request("POST", "/auth/resend-verification", { email }),
      confirmEmail: ({ token, password }) =>
        request("POST", "/auth/confirm-email", { token, password }),
      resetPassword: ({ token, password }) =>
        request("POST", "/auth/reset-password", { token, password }),
      getAccount: () => request("GET", "/auth/account"),
      deleteAccount: ({ password, ownProjects, sharedProjects }) =>
        request("POST", "/auth/delete-account", { password, ownProjects, sharedProjects }),
    },
    dashboard: { getOverview: () => request("GET", "/dashboard") },
    projects: {
      list: () => request("GET", "/projects"),
      get: (id) => request("GET", project(id)),
      getOverview: (id) => request("GET", `${project(id)}/overview`),
      create: (input) => request("POST", "/projects", projectBody(input)),
      update: (id, input) => request("PUT", project(id), projectBody(input)),
      remove: (id) => request("DELETE", project(id)),
      listExperiments: (id) => request("GET", `${project(id)}/experiments`),
      addExperiment: (id, { name, description }) =>
        request("POST", `${project(id)}/experiments`, { name, description }),
    },
    documents: {
      list: (projectId) => request("GET", `${project(projectId)}/documents`),
      get: (projectId, id) => request("GET", document(projectId, id)),
      upload: ({ projectId, category, experimentId, file }, onProgress) =>
        upload(
          `${project(projectId)}/documents`,
          { file, category, ...(experimentId && { experimentId }) },
          onProgress,
        ),
      reprocess: (projectId, id) => request("POST", `${document(projectId, id)}/reprocess`),
      remove: (projectId, id) => request("DELETE", document(projectId, id)),
      downloadOriginal: (projectId, id) => download(`${document(projectId, id)}/original`),
      addRequirement: (projectId, id, { kind, statement }) =>
        request("POST", `${document(projectId, id)}/requirements`, { kind, statement }),
      decideRequirement: (projectId, id, requirementId, decision) =>
        request("PUT", `${document(projectId, id)}/requirements/${part(requirementId)}`, {
          decision,
        }),
      verify: (projectId, id) => request("POST", `${document(projectId, id)}/verify`),
    },
    datasets: {
      list: (projectId) => request("GET", `${project(projectId)}/datasets`),
      register: ({ projectId, target, file }, onProgress) => {
        const datasets = `${project(projectId)}/datasets`;
        if (target.kind === "version") {
          return upload(`${datasets}/${part(target.datasetId)}/versions`, { file }, onProgress);
        }
        const { name, experimentId, description } = target;
        return upload(
          datasets,
          { file, name, description, ...(experimentId && { experimentId }) },
          onProgress,
        );
      },
      downloadOriginal: (projectId, datasetId, number) =>
        download(`${version({ projectId, datasetId, version: number })}/original`),
      getOverview: (s) => request("GET", version(s) + methodology(s)),
      listRows: (projectId, datasetId, number, { page, pageSize }) => {
        const rows = `${version({ projectId, datasetId, version: number })}/rows`;
        return request("GET", `${rows}?page=${page}&pageSize=${pageSize}`);
      },
      setMapping: (s, column, variable) =>
        request("PUT", `${version(s)}/mappings`, {
          methodologyId: s.methodologyId,
          column,
          variable,
        }),
      confirmSuggestedMappings: (s) =>
        request("POST", `${version(s)}/mappings/confirm-suggested`, {
          methodologyId: s.methodologyId,
        }),
      prepareResearchSet: (s) =>
        request("POST", `${version(s)}/research-set`, { methodologyId: s.methodologyId }),
    },
    validation: {
      getSetup: (s) => request("GET", `${version(s)}/validation-setup${methodology(s)}`),
      start: ({ projectId, datasetId, version: number, methodologyId, type, checks }) =>
        request("POST", `${project(projectId)}/validation-runs`, {
          datasetId,
          version: number,
          methodologyId,
          type,
          checks,
        }),
      getRun: (projectId, id) => request("GET", run(projectId, id)),
      listRuns: (projectId) => request("GET", `${project(projectId)}/validation-runs`),
      getResults: (projectId, id) => request("GET", `${run(projectId, id)}/results`),
      getAffectedRows: (projectId, id) =>
        request("GET", `${project(projectId)}/findings/${part(id)}/rows`),
      setReviewStatus: (projectId, id, status) =>
        request("PUT", `${project(projectId)}/findings/${part(id)}/review`, { status }),
    },
    explanations: {
      getConsent: () => request("GET", "/ai-consent"),
      giveConsent: (version) => request("PUT", "/ai-consent", { version }),
      withdrawConsent: () => request("DELETE", "/ai-consent"),
      get: (projectId, runId) => request("GET", `${run(projectId, runId)}/explanations`),
      generate: (projectId, runId, findingIds) =>
        request("POST", `${run(projectId, runId)}/explanations`, { findingIds }),
      giveFeedback: (projectId, id, { rating, note }) =>
        request("PUT", `${project(projectId)}/explanations/${part(id)}/feedback`, { rating, note }),
    },
    reports: {
      list: (projectId) => request("GET", `${project(projectId)}/reports`),
      get: (projectId, id) => request("GET", `${project(projectId)}/reports/${part(id)}`),
      generate: (projectId, runId, type) =>
        request("POST", `${run(projectId, runId)}/reports`, { type }),
      download: (projectId, id) => download(`${project(projectId)}/reports/${part(id)}/pdf`),
    },
    activity: {
      list: ({ projectId, type, page, pageSize }) => {
        const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
        if (projectId) query.set("projectId", projectId);
        if (type) query.set("type", type);
        return request("GET", `/activity?${query}`);
      },
    },
  };
}

const part = encodeURIComponent;

const methodology = ({ methodologyId }: { methodologyId: string | null }) =>
  methodologyId ? `?methodologyId=${part(methodologyId)}` : "";

/** Only the fields the backend knows. It refuses any others. */
const projectBody = ({ name, description, category, status }: ProjectInput) => ({
  name,
  description,
  category,
  status,
});

function noAnswer(): ServiceError {
  return new ServiceError("unavailable", "The service did not respond. Try again.");
}

function toError(text: string): ServiceError {
  try {
    const { code, message } = JSON.parse(text) as { code: string; message: string };
    if (CODES.includes(code) && message) return new ServiceError(code as ServiceErrorCode, message);
  } catch {
    // Not an answer of the backend itself, for example of a proxy.
  }
  return new ServiceError("unknown", "Something went wrong. Try again.");
}
