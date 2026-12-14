import {
  text
} from './view-dom.js?v=studio113auth';

export function renderPlaces(parent, evidence) {
  const values = Array.isArray(evidence) ? evidence : [];
  const places = values.filter(v => v.kind === 'place').slice(0, 3);
  if (places.length) {
    const group = text('section', '', parent, 'place-results');
    text('small', '附近地点 · 高德地图', group);
    for (const value of places) {
      const row = text('div', '', group, 'place-result');
      text('b', value.name, row);
      text('p', value.address, row);
      try {
        const destination = new URL(value.navigation_url);
        if (destination.protocol === 'https:' && destination.hostname === 'uri.amap.com' && destination.pathname === '/navigation') {
          const map = text('a', '查看地图', row);
          map.href = destination.href;
          map.rel = 'noopener noreferrer';
          if (!document.body.classList.contains('embedded')) map.target = '_blank';
        }
      } catch {}

      const distance = Number(value.distance_m);
      if (value.distance_m !== '' && value.distance_m != null && Number.isFinite(distance) && distance >= 0) text('small', '距离约 ' + Math.round(distance) + ' 米', row);
    }
    text('small', '地点信息不代表现场适合拍摄，开放情况请出发前确认。', group);
  }
  for (const value of values.filter(v => v.kind === 'route').slice(0, 2)) {
    const row = text('section', '', parent, 'place-result');
    text('b', value.destination, row);
    if (Number.isFinite(value.duration_seconds)) text('p', '预计步行 ' + Math.ceil(value.duration_seconds / 60) + ' 分钟', row);
    let url;
    try {
      url = new URL(value.navigation_url);
    } catch {
      continue;
    }
    if (url.protocol === 'https:' && url.hostname === 'uri.amap.com' && url.pathname === '/navigation') {
      const link = text('a', '打开地图前往', row);
      link.href = url.href;
      if (!document.body.classList.contains('embedded')) link.target = '_blank';
      link.rel = 'noopener noreferrer';
    }
  }
}
