export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

let token = sessionStorage.getItem('cammate.agent.token') || '';
export function setToken(value) {
  token = value || '';
  if (token) sessionStorage.setItem('cammate.agent.token', token);
  else sessionStorage.removeItem('cammate.agent.token');
}
export const hasToken = () => Boolean(token);
export function headers() {
  return token ? {
    Authorization: `Bearer ${token}`
  } : {};
}

export async function request(path, {
  method = 'GET',
  body,
  signal,
  raw = false
} = {}) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin) throw new Error('不能向外部地址发送登录信息');
  const sentToken = token;
  let response;
  try {
    response = await fetch(url, {
      method,
      signal,
      headers: {
        ...headers(),
        ...(body === undefined ? {} : {
          'Content-Type': 'application/json'
        })
      },
      ...(body === undefined ? {} : {
        body: JSON.stringify(body)
      })
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError('网络连接中断，请检查网络后重试。', 0);
  }
  if (!response.ok) {
    let data = {};
    try {
      data = await response.json();
    } catch {}
    if (response.status === 401 && token === sentToken) {
      setToken('');
      window.dispatchEvent(new Event('cammate-session-expired'));
    }
    const detail = typeof data.detail === 'string' ? data.detail :
      response.status === 422 ? '请检查照片和输入内容。' : `请求未成功（${response.status}）`;
    throw new ApiError(detail, response.status);
  }
  if (raw) return response;
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError('服务响应不完整，请重新连接。', response.status);
  }
}

export const post = (path, body = {}, signal) => request(path, {
  method: 'POST',
  body,
  signal
});
