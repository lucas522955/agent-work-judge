/**
 * bridge-client.mjs — 零依赖 HTTP 客户端（兼容 Node 18+ 与浏览器）
 * 负责与 Python `awj.py live-ui` 服务（默认 http://127.0.0.1:8780）通信。
 */

export class BridgeClient {
  constructor(baseUrl = 'http://127.0.0.1:8780') {
    this.baseUrl = String(baseUrl || 'http://127.0.0.1:8780').replace(/\/+$/, '');
  }

  async health() {
    try {
      const res = await fetch(`${this.baseUrl}/api/health`);
      if (!res.ok) return { ok: false, status: res.status };
      return await res.json();
    } catch (err) {
      return { ok: false, error: String(err?.message || err) };
    }
  }

  async ingest(payload) {
    const res = await fetch(`${this.baseUrl}/api/ingest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({ ok: false }));
    return { status: res.status, ...data };
  }

  async listSessions() {
    const res = await fetch(`${this.baseUrl}/api/sessions`);
    if (!res.ok) throw new Error(`listSessions failed: HTTP ${res.status}`);
    return await res.json();
  }

  async getSession(sessionId) {
    const res = await fetch(`${this.baseUrl}/api/session/${encodeURIComponent(sessionId)}`);
    if (!res.ok) return null;
    return await res.json();
  }

  async runAutoJudge(sessionId) {
    const res = await fetch(`${this.baseUrl}/api/session/${encodeURIComponent(sessionId)}/auto-judge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
    return await res.json();
  }

  reportUrl(sessionId) {
    return `${this.baseUrl}/api/session/${encodeURIComponent(sessionId)}/report.html`;
  }
}
