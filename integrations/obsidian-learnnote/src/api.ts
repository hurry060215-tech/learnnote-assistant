import { Buffer } from "buffer";
import { request as requestHttp } from "http";
import { request as requestHttps } from "https";
import { MAX_ARCHIVE_COMPRESSED_BYTES, normalizeBackendUrl } from "./core.mjs";
import type {
  LearnNoteHealth,
  LearnNoteIntegrationManifest,
  LearnNoteTask,
  QuestionHistoryItem,
  QuestionResult,
  TaskListResponse
} from "./types";

// This plugin is desktop-only. Use the desktop HTTP client for the user's
// selected loopback server. No browser session, ambient cookies or redirects.
function localRequest(base: string, path: string, body?: unknown): Promise<{ status: number; bytes: Buffer }> {
  const url = new URL(normalizeBackendUrl(base) + path);
  const payload = body === undefined ? undefined : Buffer.from(JSON.stringify(body), "utf8");
  const request = url.protocol === "https:" ? requestHttps : requestHttp;
  return new Promise((resolve, reject) => {
    const req = request(url, {
      agent: false,
      method: payload ? "POST" : "GET",
      ...(url.hostname === "localhost" ? {
        family: 4,
        lookup: (_host, _options, done) => done(null, "127.0.0.1", 4)
      } : {}),
      headers: payload ? { "Content-Type": "application/json", "Content-Length": payload.byteLength } : {}
    }, response => {
      const chunks: Buffer[] = [];
      let length = 0;
      const status = response.statusCode ?? 0;
      response.on("error", reject);
      response.on("aborted", () => reject(new Error("本机服务中断了传输，请重试。")));
      if (status >= 300 && status < 400) {
        reject(new Error("LearnNote 地址发生跳转。请填写本机工作台的直接地址。"));
        response.destroy();
        return;
      }
      const refuse = () => {
        reject(new Error("本次传输超过 60 MiB，请缩小资料范围。"));
        response.destroy();
      };
      if (Number(response.headers["content-length"]) > MAX_ARCHIVE_COMPRESSED_BYTES) return refuse();
      response.on("data", (chunk: Buffer) => {
        length += chunk.length;
        if (length > MAX_ARCHIVE_COMPRESSED_BYTES) return refuse();
        chunks.push(chunk);
      });
      response.on("end", () => resolve({ status, bytes: Buffer.concat(chunks, length) }));
    });
    req.on("error", reject);
    req.setTimeout(300_000, () => req.destroy(new Error("本机 LearnNote 长时间未响应，请检查工作台。")));
    req.end(payload);
  });
}

export class LearnNoteApi {
  constructor(private readonly backendUrl: () => string) {}

  private async json<T>(path: string, body?: unknown): Promise<T> {
    const response = await localRequest(this.backendUrl(), path, body);
    let value;
    try {
      value = JSON.parse(response.bytes.toString("utf8"));
    } catch {
      throw new Error(`本机服务未返回有效的 LearnNote 数据 (${response.status})`);
    }
    if (response.status < 200 || response.status >= 300) {
      const detail = value?.detail;
      const message = typeof detail === "string" ? detail : detail?.message || detail?.code;
      throw new Error(message || `LearnNote 请求失败 (${response.status})`);
    }
    return value as T;
  }

  health(): Promise<LearnNoteHealth> {
    return this.json<LearnNoteHealth>("/api/health");
  }

  integrationManifest(): Promise<LearnNoteIntegrationManifest> {
    return this.json<LearnNoteIntegrationManifest>("/api/integrations/manifest");
  }

  async tasks(): Promise<LearnNoteTask[]> {
    const response = await this.json<TaskListResponse>("/api/tasks");
    return (response.tasks || [])
      .filter(task => task.status === "success" && Boolean(task.note_path))
      .sort((left, right) => String(right.updated_at || "").localeCompare(String(left.updated_at || "")));
  }

  async task(taskId: string): Promise<LearnNoteTask> {
    const response = await this.json<{ task: LearnNoteTask }>(`/api/tasks/${encodeURIComponent(taskId)}`);
    return response.task;
  }

  async bundle(taskId: string): Promise<ArrayBuffer> {
    const response = await localRequest(
      this.backendUrl(), `/api/tasks/${encodeURIComponent(taskId)}/exports/bundle?include_annotations=true`
    );
    if (response.status < 200 || response.status >= 300) {
      throw new Error(`资料包下载失败 (${response.status})`);
    }
    return Uint8Array.from(response.bytes).buffer;
  }

  question(taskId: string, question: string): Promise<QuestionResult> {
    return this.json<QuestionResult>(`/api/tasks/${encodeURIComponent(taskId)}/qa`, {
      question
    });
  }

  async questionHistory(taskId: string): Promise<QuestionHistoryItem[]> {
    const response = await this.json<{ items: QuestionHistoryItem[] }>(`/api/tasks/${encodeURIComponent(taskId)}/qa`);
    return response.items || [];
  }
}
