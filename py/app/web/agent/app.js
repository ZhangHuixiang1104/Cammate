import {
  CreationManager
} from './creation-manager.js?v=studio114web';
import {
  ReferenceContext
} from './reference-context.js?v=studio114web';
import {
  currentLocation,
  receiveLocation
} from './location.js?v=studio114web';
import {
  renderAnswer
} from './view-answer.js?v=studio114web';
import {
  installWorkspaceLayout
} from './layout.js?v=studio114web';
import {
  request,
  post,
  setToken,
  hasToken
} from './api.js?v=studio114web';
import {
  createScope,
  runActive,
  jobActive,
  statuses,
  toolLabels
} from './state.js?v=studio114web';
import {
  readEvents
} from './stream.js?v=studio114web';
import {
  PreviewImages,
  encodePhoto
} from './media.js?v=studio114web';
import {
  $,
  visible,
  text,
  notice,
  busy,
  stage,
  messages,
  plan,
  task
} from './views.js?v=studio114web';

import {SessionGuard, syncAuthRoute, readWebEntry} from './session-guard.js?v=studio114web';

installWorkspaceLayout();
const authGuard = new SessionGuard();
let authMode = 'login', authPending = false, hostSessionTimer;
function requireSession() {
  if (authGuard.authenticated) return true;
  if (authGuard.phase === 'guest') $('email').focus();
  return false;
}
function navigationAccess() {
  document.querySelectorAll('[data-tab], [data-new], #history-toggle').forEach(button => {
    button.disabled = !authGuard.authenticated;
  });
}
function authMessage(message = '') {
  $('auth-error').textContent = message;
  visible('auth-error', Boolean(message));
}
const selectedReference = new ReferenceContext(image);
const creationManager = new CreationManager({
  afterDelete: () => {
    previews.clear();
    return tasks();
  },
  onError: notice
});
const scope = createScope();
const jobScope = createScope();
const previews = new PreviewImages();
let user = null,
  conversation = '',
  currentRun = null,
  currentJob = null;
let file = null,
  fileURL = '',
  posting = false,
  submission = null,
  tab = 'chat',
  jobWatchId = null;
let cursor = null;
let clearPhotoOnSend = false;
const key = () => `cammate.agent.conversation.${user?.id || ''}`;

function image(path, element) {
  return previews.show(path, element, scope.signal);
}
const safe = operation => Promise.resolve().then(operation).catch(error => {
  if (error.name !== 'AbortError') notice(error.message);
});

function photo(selected) {
  file = selected;
  if (fileURL) URL.revokeObjectURL(fileURL);
  fileURL = file ? URL.createObjectURL(file) : '';
  $('photo').value = '';
  visible('photo-context', Boolean(file));
  if (file) {
    $('photo-preview').src = fileURL;
    $('photo-name').textContent = file.name;
  } else $('photo-preview').removeAttribute('src');
}

function clearWorkspace() {
  currentRun = null;
  currentJob = null;
  jobWatchId = null;
  jobScope.reset();
  visible('plan-card', false);
  visible('job-card', false);
  visible('history-card', false);
  $('result').removeAttribute('src');
  $('events').replaceChildren();
  busy(false);
}

function showTab(next) {
  tab = next;
  scope.reset();
  jobScope.reset();
  jobWatchId = null;
  visible('chat-page', next === 'chat');
  visible('tasks-page', next === 'tasks');
  visible('job-page', next === 'job');
  visible('send-form', next === 'chat' && Boolean(user));
  document.querySelectorAll('[data-tab]').forEach(button => button.classList.toggle('active', button.dataset.tab === next));
  $('sidebar').classList.remove('open');
}
async function history() {
  const version = scope.version;
  const data = await request('/agent/conversations', {
    signal: scope.signal
  });
  if (!scope.current(version)) return;
  $('conversations').replaceChildren();
  if (!data.items.length) text('p', '你的创作对话会保存在这里。', $('conversations'), 'small');
  for (const item of data.items) {
    const button = text('button', '', $('conversations'), item.id === conversation ? 'selected' : '');
    text('b', item.title, button);
    text('span', new Date(item.updated_at * 1000).toLocaleDateString(), button);
    button.onclick = () => safe(() => open(item.id));
  }
}
async function inspect(runId) {
  const version = scope.version;
  const run = await request(`/agent/runs/${runId}`, {
    signal: scope.signal
  });
  if (!scope.current(version)) return;
  visible('history-card', true);
  $('history-detail').replaceChildren();
  text('div', statuses[run.status] || run.status, $('history-detail'), 'plan-kicker');
  renderAnswer($('history-detail'), run.reply, run.message, image, false);
  if (run.plan) {
    text('h3', run.plan.title, $('history-detail'));
    text('p', run.plan.rationale, $('history-detail'));
    const list = text('ol', '', $('history-detail'));
    run.plan.steps.forEach(step => text('li', step, list));
  }
  if (run.job_id) safe(() => beginJob(run.job_id, version));
  $('history-card').scrollIntoView({
    behavior: 'smooth',
    block: 'start'
  });
}
async function open(id) {
  if (!requireSession()) return;
  showTab('chat');
  clearWorkspace();
  photo(null);
  notice();
  const version = scope.version;
  busy(true, '正在恢复你的创作对话');
  try {
    const data = await request(`/agent/conversations/${id}`, {
      signal: scope.signal
    });
    if (!scope.current(version)) return;
    conversation = id;
    sessionStorage.setItem(key(), id);
    clearPhotoOnSend = false;
    await selectedReference.select(data.reference_id);
    $('title').textContent = data.title;
    messages(data.turns, runId => safe(() => inspect(runId)), image);
    if (data.has_photo) {
      visible('saved-photo', true);
      image(`/agent/conversations/${id}/photo`, $('saved-photo-preview'));
    } else visible('saved-photo', false);
    await history();
    if (!scope.current(version)) return;
    if (data.latest_run_id) {
      const run = await request(`/agent/runs/${data.latest_run_id}`, {
        signal: scope.signal
      });
      if (!scope.current(version)) return;
      renderRun(run, version);
      if (runActive(run.status)) safe(() => watch(run.run_id, version));
    } else busy(false);
  } catch (error) {
    if (scope.current(version)) busy(false);
    throw error;
  }
}

function renderRun(run, version) {
  currentRun = run;
  busy(runActive(run.status));
  plan(run, image);
  $('events').replaceChildren();
  for (const step of run.steps || []) stage('tool_finished', step);
  $('run-status').textContent = statuses[run.status] || '创作对话';
  if (run.status === 'failed') notice(run.message || '本轮处理未成功，可以调整输入后再试。');
  if (run.job_id && jobWatchId !== run.job_id) safe(() => beginJob(run.job_id, version));
}
async function watch(id, version) {
  let after = 0;
  for (let retry = 0; retry < 5 && scope.current(version); retry++) {
    try {
      await readEvents(id, {
        after,
        signal: scope.signal,
        onEvent: event => {
          if (!scope.current(version)) return;
          after = Math.max(after, event.id);
          stage(event.type, event.data);
        }
      });
      if (!scope.current(version)) return;
      const run = await request(`/agent/runs/${id}`, {
        signal: scope.signal
      });
      if (!scope.current(version)) return;
      renderRun(run, version);
      if (!runActive(run.status)) {
        await open(conversation);
        return;
      }
    } catch (error) {
      if (error.name === 'AbortError') return;
    }
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  if (scope.current(version)) notice('进度连接中断，任务仍保留。点击“重新连接”恢复状态。');
}
async function beginJob(id, version) {
  if (!scope.current(version)) return;
  if (tab !== 'job') {
    showTab('job');
    version = scope.version;
  }
  jobWatchId = id;
  jobScope.reset();
  return pollJob(id, version, jobScope.version);
}
async function pollJob(id, version, revision) {
  if (!scope.current(version) || !jobScope.current(revision)) return;
  const job = await request(`/agent/creations/${id}`, {
    signal: jobScope.signal
  });
  if (!scope.current(version) || !jobScope.current(revision)) return;
  currentJob = job;
  task(job, image);
  if (jobActive(job.status)) jobScope.later(() => safe(() => pollJob(id, version, revision)), 2000);
}
async function tasks(append = false) {
  if (!requireSession()) return;
  if (!append) {
    showTab('tasks');
    cursor = null;
    $('task-list').replaceChildren();
    creationManager.reset();
  }
  const version = scope.version;
  const data = await request(`/community/creative/jobs?limit=20&status=${$('task-filter').value}${cursor ? '&before=' + cursor : ''}`, {
    signal: scope.signal
  });
  if (!scope.current(version)) return;
  visible('tasks-empty', !append && !data.items.length);
  cursor = data.next_cursor;
  visible('more-tasks', Boolean(cursor));
  for (const item of data.items) {
    const row = text('article', '', $('task-list'), 'creation-row');
    creationManager.selection(row, item.job_id);
    const card = text('button', '', row, 'creation-item');
    const img = text('img', '', card);
    img.alt = '生成作品预览';
    image(item.thumbnail_url, img);
    const body = text('div', '', card);
    text('b', item.title, body);
    text('small', `${statuses[item.status] || item.status} · ${new Date(item.created_at * 1000).toLocaleString()}`, body);
    if (item.error_message) text('small', item.error_message, body, 'failure');
    creationManager.action(row, item.job_id);
    card.onclick = () => safe(async () => {
      showTab('chat');
      clearWorkspace();
      visible('welcome', false);
      $('messages').replaceChildren();
      $('title').textContent = '创作结果';
      await beginJob(item.job_id, scope.version);
      $('job-card').scrollIntoView({
        behavior: 'smooth'
      });
    });
  }
}
async function start() {
  if (!requireSession()) return;
  showTab('chat');
  clearWorkspace();
  conversation = '';
  submission = null;
  selectedReference.clear();
  sessionStorage.removeItem(key());
  photo(null);
  notice();
  $('messages').replaceChildren();
  visible('saved-photo', false);
  visible('welcome', true);
  $('title').textContent = '摄影创作助手';
  $('goal').value = '';
  await history();
}
async function session(newToken) {
  clearTimeout(hostSessionTimer);
  const authRevision = authGuard.checking();
  navigationAccess();
  visible('workspace-shell', false);
  scope.reset();
  previews.clear();
  clearWorkspace();
  if (newToken !== undefined) setToken(newToken);
  if (!hasToken()) {
    signedOut();
    return;
  }
  const version = scope.version;
  let current;
  try {
    current = await request('/auth/me', {signal: scope.signal});
  } catch (error) {
    if (scope.current(version)) {
      setToken('');
      signedOut();
      authMessage(error.status === 401 ? '登录已失效，请重新登录。' : error.message);
    }
    return;
  }
  if (!scope.current(version) || !authGuard.accept(authRevision)) return;
  user = current;
  const entry = readWebEntry(location.search);
  if (!document.body.classList.contains('embedded') && entry.page === 'references') {
    location.replace('/references/ui');
    return;
  }
  navigationAccess();
  syncAuthRoute(true);
  authMessage();
  visible('boot', false);
  document.body.classList.add('signed-in');
  visible('auth', false);
  visible('workspace-shell', true);
  $('status').textContent = current.nickname || '创作工作台';
  visible('logout', true);
  visible('send-form', true);
  if (!document.body.classList.contains('embedded') && entry.referenceId) {
    await start();
    await selectedReference.select(entry.referenceId);
    if (entry.compose) $('goal').value = '我想使用这张参考图进行创作，请先帮我确认方案。';
    window.history.replaceState(null, '', '/agent/ui');
    $('goal').focus();
    return;
  }
  const saved = sessionStorage.getItem(key());
  const recent = saved ? null : await request('/agent/conversations', {
    signal: scope.signal
  });
  if (!scope.current(version)) return;
  const resume = saved || recent?.items[0]?.id;
  if (resume) {
    try {
      await open(resume);
      return;
    } catch (error) {
      if (error.status !== 404) throw error;
      sessionStorage.removeItem(key());
    }
  }
  await start();
}

function signedOut() {
  authGuard.guest();
  navigationAccess();
  syncAuthRoute(false);
  receiveLocation(null);
  document.querySelectorAll('.photo-viewer').forEach(element => element.remove());
  scope.reset();
  previews.clear();
  user = null;
  conversation = '';
  photo(null);
  clearWorkspace();
  posting = false;
  submission = null;
  clearPhotoOnSend = false;
  selectedReference.clear();
  ['messages', 'conversations', 'task-list', 'history-detail', 'plan'].forEach(id => $(id).replaceChildren());
  $('goal').value = '';
  $('password').value = '';
  visible('saved-photo', false);
  visible('reconnect', false);
  visible('boot', false);
  document.body.classList.remove('signed-in');
  visible('auth', true);
  visible('workspace-shell', false);
  visible('send-form', false);
  visible('logout', false);
  $('status').textContent = '你的摄影创作空间';
}

document.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => {
  if (requireSession()) safe(() => button.dataset.tab === 'tasks' ? tasks() : conversation ? open(conversation) : start());
});
document.querySelectorAll('[data-new]').forEach(button => button.onclick = () => { if (requireSession()) safe(start); });
document.querySelectorAll('[data-attach]').forEach(button => button.onclick = () => $('photo').click());
document.querySelectorAll('[data-prompt]').forEach(button => button.onclick = () => {
  $('goal').value = button.dataset.prompt;
  $('goal').focus();
});
$('history-toggle').onclick = () => $('sidebar').classList.toggle('open');
$('embedded-history').onclick = () => $('sidebar').classList.toggle('open');
$('remove-photo').onclick = () => {
  photo(null);
  visible('saved-photo', false);
  clearPhotoOnSend = true;
};
$('remove-saved-photo').onclick = () => {
  photo(null);
  visible('saved-photo', false);
  clearPhotoOnSend = true;
};
$('photo').onchange = () => safe(async () => {
  const selected = $('photo').files[0];
  if (selected) {
    await encodePhoto(selected);
    photo(selected);
  }
});
$('reconnect').onclick = () => safe(() => tab === 'tasks' ? tasks() : conversation ? open(conversation) : start());
$('more-tasks').onclick = () => safe(() => tasks(true));
$('back-from-job').onclick = () => safe(() => tasks());
$('refresh-tasks').onclick = () => safe(() => tasks());
$('task-filter').onchange = () => safe(() => tasks());
$('delete-selected').onclick = () => creationManager.remove();
$('delete-job').onclick = () => currentJob && creationManager.remove([currentJob.job_id]);
$('revise').onclick = () => {
  $('goal').focus();
  $('goal').placeholder = '告诉我你想调整的地方…';
};
$('send-form').onsubmit = event => {
  event.preventDefault();
  safe(async () => {
    if (!requireSession()) return;
    if (posting || runActive(currentRun?.status)) return;
    const goal = $('goal').value.trim();
    if (!goal) {
      $('goal').focus();
      return;
    }
    posting = true;
    busy(true);
    notice();
    const version = scope.version;
    try {
      const image_base64 = await encodePhoto(file);
      if (!scope.current(version)) return;
      if (!conversation) {
        const created = await post('/agent/conversations', {
          title: goal.slice(0, 30)
        }, scope.signal);
        if (!scope.current(version)) return;
        conversation = created.id;
        sessionStorage.setItem(key(), conversation);
      }
      const body = {
        goal,
        clear_photo: clearPhotoOnSend,
        reference_id: selectedReference.id,
        location: currentLocation(),
        place_tag: $('place').value.trim(),
        ...(image_base64 ? {
          image_base64
        } : {})
      };
      const fingerprint = JSON.stringify(body);
      if (submission?.fingerprint !== fingerprint) submission = {
        fingerprint,
        request_id: crypto.randomUUID()
      };
      await post(`/agent/conversations/${conversation}/messages`, {
        ...body,
        request_id: submission.request_id
      }, scope.signal);
      if (!scope.current(version)) return;
      $('goal').value = '';
      submission = null;
      await open(conversation);
    } finally {
      posting = false;
      if (scope.current(version) && !runActive(currentRun?.status)) busy(false);
    }
  });
};
$('cancel').onclick = () => safe(async () => {
  if (currentRun) {
    await post(`/agent/runs/${currentRun.run_id}/cancel`, {}, scope.signal);
    await open(conversation);
  }
});
$('confirm').onclick = () => safe(async () => {
  if (!currentRun || $('confirm').disabled) return;
  $('confirm').disabled = true;
  const version = scope.version;
  try {
    const value = await post(`/agent/runs/${currentRun.run_id}/confirm`, {
      confirmed: true
    }, scope.signal);
    if (scope.current(version)) {
      visible('plan-card', false);
      await beginJob(value.job_id, version);
    }
  } finally {
    $('confirm').disabled = false;
  }
});
for (const [id, action] of [
    ['cancel-job', 'cancel'],
    ['retry-job', 'retry']
  ]) $(id).onclick = () => safe(async () => {
  if (!currentJob || $(id).disabled) return;
  $(id).disabled = true;
  const target = currentJob.job_id,
    version = scope.version;
  jobScope.reset();
  const revision = jobScope.version;
  try {
    await post(`/agent/jobs/${target}/${action}`, {}, scope.signal);
    if (scope.current(version) && jobScope.current(revision)) await beginJob(target, version);
  } finally {
    $(id).disabled = false;
  }
});
$('save-result').onclick = () => safe(async () => {
  if (!currentJob || currentJob.status !== 'success') return;
  const id = currentJob.job_id;
  if (document.body.classList.contains('embedded')) {
    location.href = `cammate://save/${id}`;
    return;
  }
  const response = await request(`/agent/jobs/${id}/image`, {
    signal: scope.signal,
    raw: true
  });
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `cammate-${id}.jpg`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
});
$('auth-form').onsubmit = event => {
  event.preventDefault();
  if (authPending || !$('auth-form').reportValidity()) return;
  authPending = true;
  authMessage();
  safe(async () => {
    $('login').disabled = true;
    $('register').disabled = true;
    $('auth-form').setAttribute('aria-busy', 'true');
    try {
      const email = $('email').value.trim();
      const data = await request(`/auth/${authMode}`, {
        method: 'POST', auth: false,
        body: {email, password: $('password').value,
          ...(authMode === 'register' ? {nickname: email.split('@')[0]} : {})}
      });
      $('password').value = '';
      await session(data.bearer_token);
    } catch (error) {
      authMessage(error.message);
    } finally {
      authPending = false;
      $('login').disabled = false;
      $('register').disabled = false;
      $('auth-form').removeAttribute('aria-busy');
    }
  });
};
$('register').onclick = () => {
  if (authPending) return;
  authMode = authMode === 'login' ? 'register' : 'login';
  $('login').textContent = authMode === 'login' ? '登录 Cammate' : '注册并开始';
  $('register').textContent = authMode === 'login' ? '没有账号？创建账号' : '已有账号？返回登录';
  $('auth-title').textContent = authMode === 'login' ? '登录你的摄影空间' : '创建你的 Cammate 账号';
  $('password').autocomplete = authMode === 'login' ? 'current-password' : 'new-password';
  authMessage();
};
$('logout').onclick = () => safe(async () => {
  try {
    await post('/auth/logout');
  } finally {
    if (user) sessionStorage.removeItem(key());
    setToken('');
    signedOut();
    if (document.body.classList.contains('embedded')) location.href = 'cammate://logout';
  }
});
window.addEventListener('cammate-session-expired', () => {
  signedOut();
  authMessage('登录已失效，请重新登录。');
  if (document.body.classList.contains('embedded')) location.href = 'cammate://logout';
});
window.CammateHost = {
  receiveSession(data) {
    document.body.classList.add('embedded');
    if (data.location) receiveLocation(data.location);
    safe(async () => {
      await session(data.token);
      if (!requireSession()) return;
      if (data.referenceId) {
        await start();
        await selectedReference.select(data.referenceId);
        $('goal').focus();
      }
      if (data.section === 'tasks') {
        await tasks();
        return;
      }
      if (data.nativePhotoPath) {
        const response = await request(data.nativePhotoPath, {
          signal: scope.signal,
          raw: true
        });
        const blob = await response.blob();
        photo(new File([blob], '当前照片.jpg', {
          type: 'image/jpeg'
        }));
        visible('saved-photo', false);
      }
    });
  }
};
window.addEventListener('pagehide', () => {
  scope.reset();
  jobScope.reset();
  previews.clear();
  if (fileURL) URL.revokeObjectURL(fileURL);
});
window.addEventListener('pageshow', event => {
  if (event.persisted && location.hash !== '#app') safe(() => session());
});
window.addEventListener('popstate', () => syncAuthRoute(authGuard.authenticated));
window.addEventListener('pageshow', event => {
  if (event.persisted && location.hash !== '#app') safe(() => session());
});
window.addEventListener('popstate', () => syncAuthRoute(authGuard.authenticated));
navigationAccess();
if (window.__cammateSession) window.CammateHost.receiveSession(window.__cammateSession);
else if (location.hash !== '#app') safe(() => session());
else hostSessionTimer = setTimeout(() => {
  signedOut();
  authMessage('未收到 App 登录信息，请返回 App 重新登录，或在此登录。');
}, 8000);
