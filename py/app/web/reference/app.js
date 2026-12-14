import {
  get,
  send,
  remove,
  photo,
  setToken,
  hasToken
} from './api.js?v=113web';
import {
  $,
  node,
  image,
  button,
  notice,
  clearImages
} from './view.js?v=113web';
import {
  renderDetail
} from './detail.js?v=113web';
import {ReferenceHistory} from './history.js?v=113web';
const bookmark=new ReferenceHistory();
let sessionRevision=0, hostSessionTimer;

let tab = 'mine',
  selected = null,
  timer = null,
  cursor = null,
  generation = 0,
  uploading = false,
  uploadRequest = null;
const safe = fn => Promise.resolve().then(fn).catch(error => notice(error.message));

function stop() {
  clearTimeout(timer);
  timer = null;
  generation++;
}

function native(action) {
  bookmark.save(selected,window.scrollY);
  if (!document.body.classList.contains('embedded')) {
    const match = /^(refchat|refcompose)\/([1-9]\d*)$/.exec(action);
    if (match) {
      location.assign('/agent/ui?reference=' + encodeURIComponent(match[2]) + (match[1] === 'refcompose' ? '&intent=compose' : ''));
    } else $('app-required').showModal();
    return;
  }
  location.href = 'cammate://' + action;
}
async function list(append = false) {
  stop();
  selected = null;
  bookmark.save(null);
  $('detail').hidden = true;
  $('library').hidden = false;
  $('search').hidden = tab !== 'discover';
  $('mine').classList.toggle('selected', tab === 'mine');
  $('discover').classList.toggle('selected', tab === 'discover');
  if (!append) {
    cursor = null;
    $('gallery').replaceChildren();
  }
  const stamp = generation;
  const path = tab === 'mine' ? `/references${cursor?'?before='+cursor:''}` : `/community/recommendations?scene_type=${$('scene').value}${$('query').value.trim()?'&place_tag='+encodeURIComponent($('query').value.trim()):''}&limit=12`;
  const data = await get(path);
  if (stamp !== generation) return;
  const values = data.items || [];
  cursor = data.next_cursor;
  $('more').hidden = tab !== 'mine' || !cursor;
  $('empty').hidden = values.length > 0 || append;
  $('empty').textContent = tab === 'mine' ? '还没有保存参考。上传喜欢的照片，或从发现中收藏。' : '没有合适的参考，可以上传自己的图片。';
  for (const value of values) {
    const item = value.post || value;
    const card = node('article', '', $('gallery'), 'reference-tile');
    const open = () => safe(() => tab === 'mine' ? detail(item.id) : discover(item));
    const cover = button('', card, open, 'cover');
    const img = node('img', '', cover);
    img.alt = item.title || item.caption || '拍摄参考';
    image(tab === 'mine' ? item.image_url : item.image_url + '?variant=thumb_640', img);
    button(item.title || item.caption || item.place_tag || '拍摄参考', card, open, 'tile-title');
    node('small', tab === 'mine' ? (item.status === 'success' ? '已有拍摄方案' : item.status === 'running' ? '正在分析' : '私有参考') : (value.reason || item.place_tag || '社区作品'), card);
  }
}
async function detail(id,restore=false) {
  const saved=restore?bookmark.current():null;
  const changed=selected!==id;
  stop();
  selected = id;
  $('library').hidden = true;
  $('detail').hidden = false;
  const stamp = generation;
  const data = await get('/references/' + id);
  if (stamp !== generation) return;
  bookmark.save(id,saved?.scroll||0);
  renderDetail(data, {
    generate: (ref, goal) => safe(async () => {
      await send(`/references/${ref}/plans`, {
        goal,
        request_id: crypto.randomUUID()
      });
      await detail(ref);
    }),
    deleteReference: ref => safe(async () => {
      if (!confirm('删除这张私有参考及拍摄方案？不会删除已生成的作品。')) return;
      await remove('/references/' + ref);
      clearImages();
      await list();
    }),
    shoot: (ref, version, index) => native(`refshoot/${ref}/${version}/${index}`),
    chat: ref => native('refchat/' + ref),
    compose: ref => native('refcompose/' + ref)
  });
  if(restore&&saved?.scroll){
    const scroll=()=>window.scrollTo(0,saved.scroll);
    const hero=document.querySelector('#detail-content .hero');
    if(hero?.currentSrc&&hero.complete)scroll();else hero?.addEventListener('load',scroll,{once:true});
  }else if(changed)window.scrollTo(0,0);
  if (['queued', 'running'].includes(data.versions[0]?.status)) timer = setTimeout(() => safe(() => detail(id)), 1800);
}
async function discover(post) {
  stop();
  $('library').hidden = true;
  $('detail').hidden = false;
  const root = $('detail-content');
  root.replaceChildren();
  node('h1', post.caption || '拍摄参考', root);
  const img = node('img', '', root, 'hero');
  img.alt = '社区参考作品';
  image(post.image_url + '?variant=thumb_640', img);
  node('p', '先收藏为自己的参考，再分析这张照片的构图、光线与可尝试的机位。', root);
  const requestId = crypto.randomUUID();
  const save = button('收藏并准备拍法', root, () => safe(async () => {
    if (save.disabled) return;
    save.disabled = true;
    try {
      const saved = await send('/references', {
        post_id: post.id,
        title: (post.caption || '社区参考').slice(0, 80),
        request_id: requestId
      });
      await send(`/references/${saved.id}/plans`, {
        goal: '给我三种适合这张参考图的手机拍法',
        request_id: requestId
      });
      await detail(saved.id);
    } finally {
      save.disabled = false;
    }
  }), 'primary');
}
$('mine').onclick = () => safe(() => {
  tab = 'mine';
  return list();
});
$('discover').onclick = () => safe(() => {
  tab = 'discover';
  return list();
});
$('search').onsubmit = event => {
  event.preventDefault();
  safe(() => list());
};
$('back').onclick = () => safe(() => list());
$('more').onclick = () => safe(() => list(true));
$('upload').onclick = () => $('upload-dialog').showModal();
$('close-upload').onclick = () => $('upload-dialog').close();
$('upload-form').onsubmit = event => {
  event.preventDefault();
  safe(async () => {
    if (uploading) return;
    uploading = true;
    $('save-upload').disabled = true;
    try {
      const file = $('photo').files[0];
      const title = $('title').value.trim() || '我的拍摄参考';
      if (!uploadRequest || uploadRequest.file !== file || uploadRequest.title !== title) uploadRequest = {
        file,
        title,
        id: crypto.randomUUID()
      };
      const encoded = await photo(file);
      const result = await send('/references', {
        image_base64: encoded,
        title,
        request_id: uploadRequest.id
      });
      uploadRequest = null;
      $('upload-dialog').close();
      $('photo').value = '';
      tab = 'mine';
      await detail(result.id);
    } finally {
      uploading = false;
      $('save-upload').disabled = false;
    }
  });
};
async function openSession(data = {}, embedded = false) {
    clearTimeout(hostSessionTimer);
    notice();
    stop();
    if (embedded) document.body.classList.add('embedded');
    if (data.token !== undefined) setToken(data.token);
    if (!hasToken()) { leaveSession(); return; }
    clearImages();
    const current=++sessionRevision;
      const user=await get('/auth/me');
      if(current!==sessionRevision)return;
      bookmark.configure(user.id);
      document.body.classList.remove('session-pending');
      const id=data.referenceId||bookmark.current()?.id;
      if(id){try{await detail(id,true);return;}catch(error){if(error.status!==404)throw error;}}
      await list();
}
function leaveSession() {
  ++sessionRevision;
  stop();
  clearImages();
  $('gallery').replaceChildren();
  $('detail-content').replaceChildren();
  document.body.classList.add('session-pending');
  if (document.body.classList.contains('embedded')) location.href='cammate://logout';
  else location.replace('/agent/login?next=references');
}
window.CammateHost = {
  receiveSession(data) {
    safe(()=>openSession(data,true));
  }
};
window.addEventListener('cammate-session-expired',leaveSession);
$('web-logout').onclick=()=>safe(async()=>{
  try { await send('/auth/logout',{}); }
  finally { setToken('');leaveSession(); }
});
$('close-app-required').onclick=()=>$('app-required').close();
window.addEventListener('pagehide', () => {
  clearTimeout(hostSessionTimer);
  stop();
  clearImages();
});
window.addEventListener('pageshow',event=>{
  if(event.persisted&&!document.body.classList.contains('embedded'))safe(()=>openSession());
});
if (window.__cammateSession) window.CammateHost.receiveSession(window.__cammateSession);
else if(location.hash==='#app') {
  document.body.classList.add('embedded');
  hostSessionTimer=setTimeout(()=>notice('未收到 App 登录信息，请返回 App 重新登录。'),8000);
} else safe(()=>openSession());
