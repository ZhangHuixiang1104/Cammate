import {
  statuses
} from './state.js?v=studio113auth';
import {
  $,
  visible
} from './view-dom.js?v=studio113auth';
export function task(job, loadImage) {
  visible('job-card', true);
  $('job-title').textContent = statuses[job.status] || '创作任务';
  $('job-copy').textContent = job.error_message || (job.status === 'success' ? '你的作品已准备好。可以保存，也可以继续新的创作。' : '你可以离开页面，稍后从创作记录回来查看。');
  if (job.result_kind === 'text') $('job-copy').textContent = ['本条是拍摄指导记录，没有生成图片。', ...(job.text_result || [])].join('\n');
  $('job-progress').value = Math.max(0, Math.min(100, job.progress || 0));
  visible('job-progress', ['queued', 'running'].includes(job.status));
  visible('cancel-job', ['queued', 'running'].includes(job.status));
  visible('retry-job', job.can_retry === true);
  visible('save-result', job.status === 'success' && Boolean(job.result_url || job.composed_image_base64));
  visible('result', job.status === 'success' && Boolean(job.result_url || job.composed_image_base64));
  visible('placeholder-note', job.implementation_status === 'placeholder');
  if ((job.preview_url || job.result_url) && loadImage) loadImage(job.preview_url || job.result_url, $('result'));
  else if (job.composed_image_base64) $('result').src = `data:image/jpeg;base64,${job.composed_image_base64}`;
  else $('result').removeAttribute('src');
}
