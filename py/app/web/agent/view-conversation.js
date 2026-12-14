import {
  statuses
} from './state.js?v=studio113auth';
import {
  $,
  visible,
  text
} from './view-dom.js?v=studio113auth';
import {
  renderAnswer
} from './view-answer.js?v=studio113auth';
export function messages(turns, inspect, loadImage) {
  $('messages').replaceChildren();
  visible('welcome', !turns.length);
  turns.forEach((turn, index) => {
    const row = text('div', '', $('messages'), 'user-row');
    if (turn.image_url && loadImage) {
      const open = text('button', '', row, 'message-photo');
      open.type = 'button';
      open.setAttribute('aria-label', '查看这次提问的图片');
      const preview = text('img', '', open);
      preview.alt = '这次提问的照片';
      preview.loading = 'lazy';
      loadImage(turn.image_url, preview);
      open.onclick = () => {
        const dialog = document.createElement('dialog');
        dialog.className = 'photo-viewer';
        const close = text('button', '关闭预览', dialog);
        close.type = 'button';
        const image = text('img', '', dialog);
        image.alt = '提问图片预览';
        if (preview.src) image.src = preview.src;
        close.onclick = () => dialog.close();
        dialog.addEventListener('close', () => dialog.remove(), {
          once: true
        });
        document.body.append(dialog);
        dialog.showModal();
      };
    }
    text('div', turn.goal, row, 'user-bubble');
    const reply = text('section', '', $('messages'), 'assistant-turn');
    reply.dataset.runId = turn.id;
    text('div', '✧', reply, 'assistant-mark');
    const content = text('div', '', reply, 'assistant-copy');
    renderAnswer(content, turn.reply, turn.message || statuses[turn.status] || '已接收，正在处理', loadImage, index === turns.length - 1);
    if (document.body.classList.contains('embedded') && turn.reply?.actions?.length) {
      const shoot = text('a', '带着建议去拍', content, 'quiet history-link');
      shoot.href = 'cammate://shoot/' + encodeURIComponent(turn.reply.actions.join('；').slice(0, 160));
    }
    if (turn.has_plan || turn.reply?.evidence?.length) {
      const link = text('button', turn.has_plan ? '查看本轮方案' : '查看调用记录', content, 'quiet history-link');
      link.type = 'button';
      link.onclick = () => inspect(turn.id);
    }
  });
}
