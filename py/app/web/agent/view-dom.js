import {
  statuses,
  toolLabels
} from './state.js?v=studio113auth';
export const $ = id => document.getElementById(id);
export const visible = (id, show) => $(id).classList.toggle('hidden', !show);
export function text(tag, value, parent, className = '') {
  const element = document.createElement(tag);
  element.textContent = value || '';
  if (className) element.className = className;
  if (parent) parent.append(element);
  return element;
}
export function notice(message = '') {
  $('error').textContent = message;
  visible('error', Boolean(message));
  visible('reconnect', Boolean(message));
}
export function busy(value, label = '正在看你的问题') {
  $('send').disabled = value;
  $('photo').disabled = value;
  $('cancel').disabled = !value;
  visible('cancel', value);
  visible('thinking', value);
  $('thinking-text').textContent = label;
}
export function stage(kind, data) {
  const line = text('div', '', $('events'), 'event-line');
  const label = toolLabels[data.tool] || (kind === 'done' ? '本轮处理结束' : '正在准备创作');
  let resultLabel = label;
  if (kind === 'tool_finished' && data.ok) {
    const result = data.result || {};
    if (data.tool === 'search_photography_knowledge') resultLabel = `查到 ${result.items?.length || 0} 段摄影指南`;
    if (data.tool === 'search_references') resultLabel = `找到 ${result.items?.length || 0} 张参考作品`;
    if (data.tool === 'search_locations') resultLabel = `找到 ${result.items?.length || 0} 个地点候选`;
    if (data.tool === 'get_shooting_conditions') resultLabel = `已查询 ${result.location || ''} ${result.day || ''} 的拍摄条件`;
  } else if (kind === 'tool_finished' && data.ok === false) resultLabel = `${label}：暂未取得结果`;
  text('span', resultLabel, line);
  if (data.elapsed_ms !== undefined) text('small', `${data.elapsed_ms} ms`, line);
  while ($('events').children.length > 50) $('events').firstChild.remove();
  if (kind.includes('tool')) $('thinking-text').textContent = label;
}
