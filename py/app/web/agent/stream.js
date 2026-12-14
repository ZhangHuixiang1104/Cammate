import {
  headers,
  ApiError
} from './api.js?v=studio112';

// The parser is separate from DOM rendering and preserves incomplete frames.
export class EventParser {
  constructor() {
    this.buffer = '';
  }
  push(text) {
    this.buffer += text;
    const frames = [];
    let match;
    while ((match = /\r?\n\r?\n/.exec(this.buffer))) {
      const frame = this.buffer.slice(0, match.index);
      this.buffer = this.buffer.slice(match.index + match[0].length);
      let type = '',
        id = '',
        data = [];
      for (const line of frame.split(/\r?\n/)) {
        if (line.startsWith('event:')) type = line.slice(6).trim();
        if (line.startsWith('id:')) id = line.slice(3).trim();
        if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
      }
      if (type && data.length) frames.push({
        type,
        id: Number(id) || 0,
        data: JSON.parse(data.join('\n'))
      });
    }
    return frames;
  }
}

export async function readEvents(runId, {
  after = 0,
  signal,
  onEvent
}) {
  const response = await fetch(`/agent/runs/${encodeURIComponent(runId)}/events?after=${after}`, {
    headers: headers(),
    signal
  });
  if (!response.ok) throw new ApiError(`进度连接未成功（${response.status}）`, response.status);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new EventParser();
  try {
    while (true) {
      const part = await reader.read();
      for (const event of parser.push(decoder.decode(part.value || new Uint8Array(), {
          stream: !part.done
        }))) {
        onEvent(event);
        if (event.type === 'done') return;
      }
      if (part.done) return;
    }
  } finally {
    try {
      await reader.cancel();
    } catch {}
    reader.releaseLock();
  }
}
