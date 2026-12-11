const access = document.querySelector('#profile-access');
const form = document.querySelector('#profile-form');
const statusLine = document.querySelector('#profile-status');
let pending = false;

function showProfile(profile) {
  form.reset();
  for (const name of ['display_name', 'degree', 'preferred_region', 'interests']) {
    form.elements.namedItem(name).value = profile[name] ?? '';
  }
  form.elements.majors.value = profile.majors.map(major => major.level + ' ' + major.code).join('\n');
  access.hidden = true;
  form.hidden = false;
}

async function requestJson(path, method, body, allowMissing = false) {
  const response = await fetch(path, {
    method, cache: 'no-store',
    headers: {'Content-Type': 'application/json'},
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
  const credentials = Object.fromEntries(new FormData(access));
  credentials.account = credentials.account.trim();
  access.reset();
  statusLine.textContent = '正在登录…';
  try {
    await requestJson('/api/account/login', 'POST', credentials);
    await loadProfile();
  } catch (error) {
    statusLine.textContent = error.message || '无法读取资料。';
  } finally {
    pending = false;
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
    signedOut();
    statusLine.textContent = '已退出登录。';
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
  location.assign('/');
});

pending = true;
loadProfile().catch(error => {
  if (error.status !== 401) statusLine.textContent = error.message;
}).finally(() => { pending = false; });
