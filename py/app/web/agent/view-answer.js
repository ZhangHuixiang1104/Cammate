import {
  renderPlaces
} from './view-places.js?v=studio113auth';
import {
  text
} from './view-dom.js?v=studio113auth';

export function cleanText(value = '') {
  return String(value).replace(/\*\*|__|`/g, '').replace(/^\s*#{1,6}\s+/gm, '')
    .replace(/\[([^\]]+)\]\([^\n)]+\)/g, '$1')
    .replace(/^\s*(?:[-*+]\s+|\d+[.)、]\s*)/gm, '').trim();
}

function details(parent, label, body) {
  if (!body) return;
  const element = text('details', '', parent, 'answer-details');
  text('summary', label, element);
  text('p', cleanText(body), element);
}

function renderWeather(parent, value) {
  const box = text('section', '', parent, 'weather-evidence');
  text('b', `${value.location || '查询地点'} · ${value.day || ''}`, box);
  const facts = [value.weather];
  if (typeof value.rain_probability === 'number') facts.push(`最高降水概率 ${value.rain_probability}%`);
  if (typeof value.wind_kmh === 'number') facts.push(`最大风速 ${value.wind_kmh} km/h`);
  text('p', facts.filter(Boolean).join(' · '), box);
  const solar = [value.sunrise && `日出 ${value.sunrise.slice(11,16)}`, value.sunset && `日落 ${value.sunset.slice(11,16)}`];
  text('p', solar.filter(Boolean).join('　'), box);
  text('small', `当地时区 ${value.timezone || ''}；预报会变化`, box);
  const source = text('a', '天气数据：Open-Meteo', box);
  source.href = 'https://open-meteo.com/';
  source.target = '_blank';
  source.rel = 'noopener noreferrer';
}

function renderEvidence(parent, values, loadImage, eager) {
  const evidence = Array.isArray(values) ? values.slice(0, 8) : [];
  for (const value of evidence.filter(item => item.kind === 'weather')) renderWeather(parent, value);
  renderPlaces(parent, evidence);
  const references = evidence.filter(item => item.kind === 'reference' && Number.isSafeInteger(item.post_id) && item.post_id > 0).slice(0, 3);
  if (references.length) {
    const group = text('details', '', parent, 'answer-details reference-evidence');
    text('summary', `找到 ${references.length} 张参考作品`, group);
    group.open = Boolean(eager);
    const gallery = text('div', '', group, 'answer-references');
    let loaded = false;
    const populate = () => {
      if (loaded || !group.open) return;
      loaded = true;
      for (const item of references) {
        const card = text('div', '', gallery, 'answer-reference');
        const photo = text('img', '', card);
        photo.alt = item.title || '参考作品';
        photo.loading = 'lazy';
        if (loadImage) loadImage(`/community/posts/${item.post_id}/image?variant=thumb_320`, photo);
        text('b', cleanText(item.title || '参考作品'), card);
        if (item.reason) text('small', cleanText(item.reason), card);
      }
    };
    group.addEventListener('toggle', populate);
    populate();
  }
  const knowledge = evidence.filter(item => item.kind === 'knowledge').slice(0, 3);
  if (knowledge.length) {
    const group = text('details', '', parent, 'answer-details knowledge-evidence');
    text('summary', `参考了 ${knowledge.length} 段摄影指南`, group);
    for (const item of knowledge) {
      text('b', cleanText(item.title || '摄影指南'), group);
      if (item.excerpt) text('p', cleanText(item.excerpt), group);
    }
  }
}

export function renderAnswer(parent, reply, legacy = '', loadImage = null, eager = false) {
  if (reply?.summary) {
    text('p', cleanText(reply.summary), parent, 'answer-summary');
    if (Array.isArray(reply.actions) && reply.actions.length) {
      const list = text('ul', '', parent, 'answer-actions');
      for (const action of reply.actions.slice(0, 3)) text('li', cleanText(action), list);
    }
    if (reply.follow_up) text('p', cleanText(reply.follow_up), parent, 'answer-question');
    details(parent, '展开补充说明', reply.details);
    renderEvidence(parent, reply.evidence, loadImage, eager);
  } else {
    const clean = cleanText(legacy);
    text('p', clean.length > 220 ? `${clean.slice(0,200)}…` : clean, parent, 'answer-summary');
    if (clean.length > 220) details(parent, '展开原回答', clean);
  }
}
