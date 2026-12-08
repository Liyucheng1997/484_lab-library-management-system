// 与后端 /api 通信。失败时抛出带中文提示的 ApiError。
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = null;
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

async function request(method, url, data) {
  let res;
  try {
    res = await fetch('/api' + url, {
      method,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'fetch', ...(data !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: data !== undefined ? JSON.stringify(data) : undefined,
    });
  } catch {
    throw new ApiError('连接不上服务器，请确认程序还在运行', 0);
  }
  let json = null;
  try { json = await res.json(); } catch { /* 非 JSON 响应 */ }
  if (res.status === 401 && !url.startsWith('/auth/') && onUnauthorized) onUnauthorized();
  if (!res.ok) throw new ApiError((json && json.error) || `请求失败（${res.status}）`, res.status);
  return json;
}

// 把 {q: '三体', page: 2} 拼成查询串，空值跳过
export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== '') p.set(k, v);
  }
  const s = p.toString();
  return s ? '?' + s : '';
}

export const api = {
  get: (url, params) => request('GET', url + qs(params)),
  post: (url, data = {}) => request('POST', url, data),
  put: (url, data = {}) => request('PUT', url, data),
  del: (url) => request('DELETE', url),
};
