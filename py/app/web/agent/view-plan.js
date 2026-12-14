import {
  $,
  visible,
  text
} from './view-dom.js?v=studio113auth';
export function plan(value, imageLoader) {
  $('plan').replaceChildren();
  visible('plan-card', Boolean(value.plan && value.status === 'awaiting_confirmation'));
  if (!value.plan) return;
  const data = value.plan;
  text('div', '等待你的确认', $('plan'), 'plan-kicker');
  text('h2', data.title, $('plan'));
  text('p', data.rationale, $('plan'), 'plan-intro');
  const reference = text('div', '', $('plan'), 'reference');
  const image = text('img', '', reference);
  image.alt = '方案选用的参考作品';
  imageLoader(data.private_reference_id ? `/references/${data.private_reference_id}/image?variant=thumb` : `/community/posts/${data.reference_post_id}/image?variant=thumb_320`, image);
  const info = text('div', '', reference);
  text('b', '本次创作的参考作品', info);
  text('small', '使用这张参考，与原始照片进行融合。', info);
  const list = text('ol', '', $('plan'), 'plan-items');
  data.steps.forEach((step, index) => {
    const item = text('li', '', list);
    text('span', String(index + 1).padStart(2, '0'), item, 'number');
    text('div', step, item);
  });
}
