import {
  request
} from '/agent/assets/api.js?v=studio113auth';
export const $ = id => document.getElementById(id);
export function node(tag, text, parent, className = '') {
  const element = document.createElement(tag);
  element.textContent = text || '';
  element.className = className;
  parent?.append(element);
  return element;
}
const urls = new Map();
export async function image(path, element) {
  if (!path) return;
  try {
    if (!urls.has(path)) {
      const response = await request(path, {
        raw: true
      });
      urls.set(path, URL.createObjectURL(await response.blob()));
      if (urls.size > 36) {
        const first = urls.keys().next().value;
        URL.revokeObjectURL(urls.get(first));
        urls.delete(first);
      }
    }
    if (element.isConnected) element.src = urls.get(path);
  } catch (error) {
    element.alt = '图片暂未加载';
  }
}
export function clearImages() {
  for (const value of urls.values()) URL.revokeObjectURL(value);
  urls.clear();
}
export function button(label, parent, action, kind = 'quiet') {
  const element = node('button', label, parent, kind);
  element.type = 'button';
  element.onclick = action;
  return element;
}
export function notice(message = '') {
  $('error').textContent = message;
  $('error').hidden = !message;
}
export function loading(label, parent) {
  return node('p', label, parent, 'muted');
}
