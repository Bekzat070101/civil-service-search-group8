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
  form.elements.majors.value = profile.majors.map(major => major.level + ' ' + major.code).join('\n');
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
  showProfile(profile || {majors: []});
  document.querySelector('#profile-catalog').replaceChildren(...catalog.map(item => {
    const entry = document.createElement('li');
    entry.textContent = [item.level, item.code, item.name].filter(Boolean).join(' · ');
    return entry;
  }));
  statusLine.textContent = profile ? '资料已读取。' : '此账号尚未保存资料。';
}

function majorRows() {
  return form.elements.majors.value.split('\n').map(line => line.trim()).filter(Boolean).map(line => {
    const match = /^(\S+)\s+([A-Za-z0-9]{1,32})$/.exec(line);
    if (!match) throw new Error('专业请按每行「学历层次 专业代码」填写。');
    return {level: match[1], code: match[2]};
  });
}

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
    location.replace('/profile');
  } catch (error) {
    statusLine.dataset.error = 'true';
    statusLine.textContent = error.message || '账号服务暂不可用。';
  } finally {
    pending = false;
    submit.disabled = toggle.disabled = false;
  }
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (pending) return;
  pending = true;
  try {
    const profile = Object.fromEntries(new FormData(form));
    profile.majors = majorRows();
    showProfile(await requestJson('/api/profile', 'PUT', profile));
    statusLine.textContent = '资料已保存。';
  } catch (error) {
    if (error.status === 401) signedOut();
    statusLine.textContent = error.message || '无法保存资料。';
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
