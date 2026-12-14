import {
  $,
  node,
  image,
  button
} from './view.js?v=113web';
export function renderDetail(data, {
  generate,
  deleteReference,
  shoot,
  chat,
  compose
}) {
  const root = $('detail-content');
  root.replaceChildren();
  node('h1', data.title, root);
  const img = node('img', '', root, 'hero');
  img.alt = '本次拍摄参考';
  image(data.image_url, img);
  const actions = node('div', '', root, 'actions');
  button('问问助手', actions, () => chat(data.id));
  button('用于创作', actions, () => compose(data.id));
  button('删除参考', actions, () => deleteReference(data.id), 'danger');
  const versions = data.versions || [];
  const active = versions[0];
  if (active && ['queued', 'running'].includes(active.status)) node('p', active.status === 'queued' ? '正在排队，离开后也会继续' : '正在分析参考并准备拍法…', root, 'progress');
  if (active?.status === 'failed') node('p', active.error || '本次分析未完成，可主动重新生成', root, 'notice');
  const form = node('form', '', root, 'plan-form');
  node('h2', versions.length ? '继续调整拍法' : '为这张参考准备拍法', form);
  const input = node('textarea', '', form);
  input.placeholder = '例如：室内自然人像，只用手机，别太摆拍';
  input.maxLength = 600;
  input.rows = 2;
  input.setAttribute('aria-label', '拍摄要求');
  const submit = node('button', versions.length ? '保存一个新版本' : '生成机位方案', form, 'primary');
  submit.type = 'submit';
  submit.disabled = active && ['queued', 'running'].includes(active.status);
  form.onsubmit = event => {
    event.preventDefault();
    generate(data.id, input.value.trim() || '给我三种适合这张参考图、能用手机实践的拍法');
  };
  node('p', '方案基于可见画面，是拍法建议，不会自动生成新图片。', root, 'muted');
  for (const [index, version] of versions.entries()) {
    if (version.status !== 'success') continue;
    const container = index === 0 ? node('section', '', root) : node('details', '', root, 'old-version');
    if (index > 0) node('summary', '查看之前的方案 · ' + new Date(version.created_at * 1000).toLocaleString(), container);
    node('h2', '这张照片值得借鉴的地方', container);
    for (const [key, label] of [
        ['subject_description', '主体'],
        ['composition', '构图'],
        ['lighting', '光线']
      ])
      if (version.analysis[key]) node('p', label + '：' + version.analysis[key], container);
    for (const uncertainty of version.analysis.uncertainties || []) node('p', uncertainty, container, 'muted');
    for (const [planIndex, plan] of version.plans.entries()) {
      const section = node('details', '', container, 'shooting-plan');
      section.open = planIndex === 0 && index === 0;
      node('summary', String(planIndex + 1).padStart(2, '0') + ' · ' + plan.name, section);
      node('p', plan.effect, section, 'effect');
      const facts = node('dl', '', section);
      for (const [key, label] of [
          ['direction', '拍摄方向'],
          ['phone_height', '手机高度'],
          ['framing', '构图'],
          ['pose', '姿态'],
          ['conditions', '适用条件']
        ]) {
        node('dt', label, facts);
        node('dd', plan[key], facts);
      }
      const steps = node('ol', '', section);
      for (const value of plan.steps) node('li', value, steps);
      button('照着拍', section, () => shoot(data.id, version.id, planIndex), 'primary');
    }
  }
  root.append(form);
}
