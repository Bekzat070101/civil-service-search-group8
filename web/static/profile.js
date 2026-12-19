const access = document.querySelector('#profile-access');
const form = document.querySelector('#profile-form');
const statusLine = document.querySelector('#profile-status');
let pending = false;
let registering = false;
let activeAccount = null;
const toggle = document.querySelector('#toggle-auth');
const submit = document.querySelector('#auth-submit');
const confirmInput = access.elements.namedItem('confirm');

function setMode(create) {
  registering = create;
  access.reset();
  statusLine.textContent = '';
  document.querySelector('#access-title').textContent = create ? '注册公考查' : '登录公考查';
  document.querySelector('#access-note').textContent = create
    ? '账号用小写字母或数字开头，可含 . _ -，共 3–64 位' : '登录后可同步收藏和查岗偏好';
  document.querySelector('#confirm-label').hidden = !create;
  confirmInput.disabled = !create;
  confirmInput.required = create;
  access.elements.password.autocomplete = create ? 'new-password' : 'current-password';
  access.elements.password.placeholder = create ? '至少 12 个字符' : '请输入密码';
  submit.textContent = create ? '注册并登录' : '登录';
  toggle.textContent = create ? '已有账号？去登录' : '还没有账号？注册账号';
}
toggle.onclick = () => { if (!pending) setMode(!registering); };

function showProfile(profile) {
  form.reset();
  for (const name of ['display_name', 'degree', 'preferred_region', 'interests']) {
    form.elements.namedItem(name).value = profile[name] ?? '';
  }
  selected = [...profile.majors];
  renderMajors();
  options.hidden = true;
  document.querySelector('#account-name').textContent = '当前账号 · ' + activeAccount;
  access.hidden = true;
  form.hidden = false;
}

async function requestJson(path, method, body, allowMissing = false) {
  const response = await fetch(path, {
    method, cache: 'no-store',
    headers: {'Content-Type': 'application/json', ...(activeAccount ? {'X-Active-Account': activeAccount} : {})},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (allowMissing && response.status === 404) return null;
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : '请核对输入格式。');
    error.status = response.status;
    throw error;
  }
  return data;
}

function signedOut() {
  form.hidden = true;
  form.reset();
  access.hidden = false;
  sessionStorage.removeItem('position-profile-draft');
}

async function loadProfile() {
  const [profile, catalog] = await Promise.all([
    requestJson('/api/profile', 'GET', null, true),
    requestJson('/api/profile/catalog', 'GET'),
  ]);
  directory = catalog;
  showProfile(profile || {majors: []});
  statusLine.textContent = profile ? '' : '此账号尚未保存资料。';
}

let directory = [], selected = [];
const picker = document.querySelector('#major-search');
const options = document.querySelector('#major-options');
const chips = document.querySelector('#major-list');
const same = (a,b) => a.level === b.level && a.code === b.code;
function majorRows() { return selected.map(({level,code}) => ({level,code})); }
function renderMajors() {
  chips.replaceChildren(...selected.map(item => {
    const major = directory.find(m => same(m,item)) || item;
    const tag = document.createElement('button');
    tag.type = 'button';
    tag.textContent = [major.name, major.level, major.code, '×'].filter(Boolean).join('  ');
    tag.setAttribute('aria-label','移除 '+tag.textContent.slice(0,-1));
    tag.onclick = () => {
      selected = selected.filter(m => !same(m,item));
      renderMajors();
      picker.focus();
    };
    return tag;
  }));
}
function suggest() {
  const q = picker.value.trim().toLowerCase();
  options.hidden = !q;
  if (!q) return;
  const degree = form.elements.degree.value;
  const level = ['硕士','博士'].includes(degree) ? '研究生' : degree;
  const rank = m => (m.level===level ? 0:2) + ([m.name,m.code.toLowerCase()].includes(q)?0:1);
  const matches = directory.filter(m => (m.name+' '+m.code).toLowerCase().includes(q) && !selected.some(x=>same(x,m)))
    .sort((a,b)=>rank(a)-rank(b)).slice(0,12);
  options.replaceChildren(...matches.map(m=>{
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = [m.name,m.level,m.code].join(' · ');
    button.onclick = () => {
      if(selected.length>=30) { statusLine.textContent='最多选择 30 个专业'; return; }
      selected.push(m);
      picker.value = '';
      options.hidden = true;
      renderMajors();
      picker.focus();
    };
    return button;
  }));
  if(!matches.length) options.textContent='没有匹配的可选专业，请试试更短的关键词';
}
picker.oninput = picker.onfocus = suggest;
document.querySelector('.major-picker').addEventListener('keydown', e=>{
  if(e.isComposing) return;
  if(e.key==='Escape'){options.hidden=true;picker.focus();options.hidden=true;}
  if(e.target===picker && e.key==='Enter'){e.preventDefault(); if(!options.hidden) options.querySelector('button')?.click();}
  if(e.key==='ArrowDown' && !options.hidden){e.preventDefault(); (e.target===picker?options.firstElementChild:e.target.nextElementSibling)?.focus();}
  if(e.key==='ArrowUp'){e.preventDefault();(e.target.previousElementSibling?.matches('button')?e.target.previousElementSibling:picker).focus();}
});
document.addEventListener('click',e=>{if(!e.target.closest('.major-picker')) options.hidden=true;});

access.addEventListener('submit', async event => {
  event.preventDefault();
  if (pending) return;
  pending = true;
  submit.disabled = toggle.disabled = true;
  statusLine.dataset.error = 'false';
  try {
    const account = access.elements.account.value.trim();
    const password = access.elements.password.value;
    if (!/^[a-z0-9][a-z0-9._-]{2,63}$/.test(account)) throw new Error('账号须为 3–64 位，以小写字母或数字开头，可含 . _ -');
    if (registering && password.length < 12) throw new Error('密码至少需要 12 个字符。');
    if (registering && password !== confirmInput.value) throw new Error('两次输入的密码不一致。');
    statusLine.textContent = registering ? '正在注册…' : '正在登录…';
    await requestJson('/api/account/' + (registering ? 'register' : 'login'), 'POST', {account, password});
    accountChanged();
    location.replace(new URLSearchParams(location.search).get('from') === 'chat' ? '/' : '/profile');
  } catch (error) {
    statusLine.dataset.error = 'true';
    statusLine.textContent = error.message || '账号服务暂不可用。';
  } finally {
    pending = false;
    submit.disabled = toggle.disabled = false;
  }
});

const feedback = document.querySelector('#save-feedback');
let feedbackTimer;
function flashSave(text, error=false) {
  clearTimeout(feedbackTimer);
  feedback.hidden=false;
  feedback.classList.toggle('failed', error);
  feedback.textContent=text;
  feedbackTimer=setTimeout(()=>feedback.hidden=true, error?6000:3200);
}
form.addEventListener('input',()=>feedback.hidden=true);
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (pending) return;
  pending = true;
  try {
    const profile = Object.fromEntries(new FormData(form));
    profile.majors = majorRows();
    showProfile(await requestJson('/api/profile', 'PUT', profile));
    statusLine.textContent = '';
    flashSave('✓  个人资料已保存');
  } catch (error) {
    if (error.status === 401) signedOut();
    flashSave(error.message || '无法保存资料，请重试。',true);
  } finally {
    pending = false;
  }
});

document.querySelector('#profile-logout').addEventListener('click', async () => {
  if (pending) return;
  pending = true;
  try {
    await requestJson('/api/account/logout', 'POST', {});
    accountChanged();
    location.replace('/profile');
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    pending = false;
  }
});

document.querySelector('#profile-apply').addEventListener('click', () => {
  const params = new URLSearchParams();
  const degree = form.elements.degree.value;
  const region = form.elements.preferred_region.value.trim();
  if (degree) params.set('degree', degree);
  if (region) params.set('location', region);
  try {
    const matching = majorRows().filter(major => major.level === degree
      || (major.level === '研究生' && ['硕士', '博士'].includes(degree)));
    if (matching.length === 1) params.set('major', matching[0].code);
  } catch (error) {
    statusLine.textContent = error.message;
    return;
  }
  sessionStorage.setItem('position-profile-draft', params.toString());
  location.assign('/positions');
});

pending = true;
sessionReady.then(async state => {
  if (state.error) throw state.error;
  activeAccount = state.account;
  if (activeAccount) {
    access.hidden = true;
    await loadProfile();
  }
}).catch(error => {
  signedOut();
  statusLine.dataset.error = 'true';
  statusLine.textContent = error.message;
}).finally(() => { pending = false; });
