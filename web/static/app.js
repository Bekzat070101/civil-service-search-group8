const $ = selector => document.querySelector(selector);
const drawer = $('#drawer');
let favorites = new Set();
let owner;
let favoritesError;
const guestCaption = '访客收藏仅保存在当前浏览器';
function savedCaption() {
  return favoritesError || (owner ? '当前账号 · ' + owner : guestCaption);
}
let savedOnly = new URLSearchParams(location.search).get('view') === 'saved';
let jobs = [];
let activeRequest;
let trigger;
let toastTimer;
let hasFilters = false;
let visibleLimit = 40;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content != null) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function notify(message) {
  clearTimeout(toastTimer);
  const status = drawer.open ? $('#detail-status') : $('#toast');
  $('#toast').textContent = '';
  status.textContent = message;
  toastTimer = setTimeout(() => { status.textContent = ''; }, 2200);
}

function jobId(job) {
  return JSON.stringify(job.key);
}

function metadata(job) {
  const row = element('div', null, 'meta');
  for (const value of [job.location || '机关地区 ' + job.key[1], job.groups[0].education, '招录 ' + job.vacancies + ' 人']) {
    row.append(element('span', value || '未注明'));
  }
  return row;
}

function showList() {
  if (drawer.open) drawer.close();
}

drawer.addEventListener('close', () => {
  $('#detail-status').textContent = '';
  if (trigger?.isConnected) trigger.focus({preventScroll: true});
  else $('#filters input').focus({preventScroll: true});
});
drawer.addEventListener('click', event => {
  if (event.target === drawer) showList();
});

function section(title) {
  const block = element('section');
  block.append(element('h3', title));
  return block;
}

function groupBlock(group, multiple) {
  const block = element('div', null, 'group');
  if (multiple) {
    const label = group.education_level + '组' + (group.matched ? '' : ' · 未匹配本次筛选');
    block.append(element('b', label, group.matched ? '' : 'inactive'));
  }
  const fields = element('dl');
  function field(label, value) {
    fields.append(element('dt', label), element('dd', value || '未注明'));
  }
  field('学历要求', group.education);
  field('政治面貌', group.politics);
  field('专业要求原文', group.majors);
  if (group.verified_majors?.length) {
    const majors = [...group.verified_majors].sort((a, b) => a.code.localeCompare(b.code));
    field('已核对专业', majors.map(major => `${major.name}（${major.code}）`).join('、'));
  }
  for (const line of (group.notes || '').split('\n')) {
    const split = line.indexOf('：');
    if (split < 0) continue;
    const name = line.slice(0, split).replace('基层工作最低年限原文', '基层经历').replace('服务基层项目工作经历', '基层项目');
    if (['职位类别', '职位层级', '专业能力测试'].includes(name)) continue;
    field(name, line.slice(split + 1));
  }
  block.append(fields);
  if (group.major_match === '原文') {
    block.append(element('p', '本次搜索命中公告原文，请向招录机关确认专业条件。', 'review'));
  } else if (['部分核对', '待核验', '未提供'].includes(group.review_state)) {
    block.append(element('p', '专业目录尚未全部核对，请结合职位表原文确认。', 'review'));
  }
  return block;
}

function detail(job, mark) {
  const panel = $('#detail');
  panel.hidden = false;
  const back = element('button', '← 返回职位列表', 'back');
  back.onclick = showList;
  const heading = element('div', null, 'row');
  const description = element('div');
  description.append(element('div', [job.agency, job.department].filter(Boolean).join(' · '), 'topline'), element('h2', job.title));
  const save = element('button', '', 'save');
  function updateSave() {
    const saved = favorites.has(jobId(job));
    save.textContent = saved ? '★ 已收藏' : '☆ 收藏';
    save.setAttribute('aria-pressed', saved);
  }
  updateSave();
  save.onclick = async () => {
    await mark.onclick();
    updateSave();
  };
  heading.append(description, save);
  const duties = section('职位职责');
  duties.append(element('p', job.duties || '未注明'));
  const requirements = section('报考条件');
  for (const group of job.groups) requirements.append(groupBlock(group, job.groups.length > 1));
  const evidence = section('官方来源');
  const links = element('div', null, 'links');
  links.append(element('span', [job.sheet, '按职位代码 ' + job.code + ' 查找'].filter(Boolean).join(' · ')));
  const link = element('a', '下载原始职位表 ↗');
  link.href = job.url;
  link.target = '_blank';
  link.rel = 'noopener';
  links.append(link);
  if (job.announcement) {
    const announcement = element('a', '查看本项目公告 ↗');
    announcement.href = job.announcement;
    announcement.target = '_blank';
    announcement.rel = 'noopener';
    links.append(announcement);
  }
  evidence.append(links);
  for (const correction of job.revisions || []) {
    const link = element('a', correction.title + ' ↗');
    link.href = correction.url;
    link.target = '_blank';
    link.rel = 'noopener';
    const item = element('p');
    item.append(link);
    evidence.append(item);
  }
  panel.replaceChildren(back, heading, metadata(job), element('p', job.project, 'sub'),
    element('p', '职位代码  ' + job.code, 'sub'));
  if (job.category || job.rank) {
    panel.append(element('p', [job.category, job.rank].filter(Boolean).join(' · '), 'sub'));
  }
  panel.append(duties, requirements, evidence);
}

function empty(title, description, action, handler) {
  const panel = $('#empty');
  panel.hidden = false;
  panel.querySelector('h2').textContent = title;
  panel.querySelector('p').textContent = description;
  const button = panel.querySelector('button');
  button.hidden = !handler;
  button.textContent = action || '';
  button.onclick = handler || null;
  $('#detail').hidden = true;
  $('#list').replaceChildren();
}

function render(preserveScroll = false) {
  if (savedOnly && favoritesError) {
    $('#summary').textContent = '读取失败';
    empty('无法读取收藏', favoritesError, '刷新', () => location.reload());
    return;
  }
  const visible = jobs.filter(job => !savedOnly || favorites.has(jobId(job)));
  $('#count').textContent = favorites.size;
  $('#all').setAttribute('aria-current', savedOnly ? 'false' : 'page');
  $('#saved').setAttribute('aria-current', savedOnly ? 'page' : 'false');
  $('#summary').textContent = (savedOnly ? '已收藏' : '共找到') + ' ' + visible.length.toLocaleString('zh-CN') + ' 个职位';
  if (!visible.length) {
    showList();
    if (savedOnly && (!favorites.size || !hasFilters)) {
      empty('暂无收藏职位', '在职位详情中点击收藏，方便稍后查看。', '浏览职位', () => switchView(false));
    } else {
      empty('没有符合条件的职位', '可减少筛选条件，或输入职位表中的完整专业名称、代码。');
    }
    return;
  }
  $('#empty').hidden = true;
  const list = $('#list');
  const buttons = visible.slice(0, visibleLimit).map((job, index) => {
    const button = element('button', null, 'job');

    const top = element('div', [job.agency, job.department].filter(Boolean).join(' · '), 'topline');
    top.append(element('span', job.code, 'code'));
    const label = element('div');
    label.append(element('strong', job.title), top);
    const wrapper = element('div', null, 'job-row');
    if (preserveScroll || index >= 8) wrapper.style.animation = 'none';
    else wrapper.style.setProperty('--delay', index * 45 + 'ms');
    const mark = element('button', null, 'bookmark');
    const key = jobId(job);
    mark.setAttribute('aria-pressed', favorites.has(key));
    mark.setAttribute('aria-label', '收藏 ' + job.title);
    mark.onclick = async () => {
      if (mark.disabled) return;
      if (favoritesError) return notify(favoritesError);
      mark.disabled = true;
      const removing = favorites.has(key);
      try {
        if (owner) {
          const response = await fetch('/api/account/favorite', {
            method: 'PUT', headers: {'Content-Type':'application/json', 'X-Active-Account':owner},
            body: JSON.stringify({key:job.key, saved:!removing}),
          });
          if (!response.ok) throw new Error((await response.json()).detail);
        } else {
          const next = new Set(favorites);
          if (removing) next.delete(key);
          else next.add(key);
          localStorage.setItem(favoritesStorageKey, JSON.stringify([...next]));
        }
        if (removing) favorites.delete(key);
        else favorites.add(key);
      } catch (error) {
        notify(error.message || '收藏更新失败');
        return;
      } finally {
        mark.disabled = false;
      }
      mark.setAttribute('aria-pressed', !removing);
      $('#count').textContent = favorites.size;
      if (savedOnly && removing) {
        showList();
        render(true);
      }
      notify(removing ? '已取消收藏' : owner ? '已保存到我的收藏' : '已收藏到当前浏览器');
    };
    button.setAttribute('aria-haspopup', 'dialog');
    button.append(label, metadata(job), element('span', '详情', 'open-label'));
    button.onclick = () => {
      detail(job, mark);
      trigger = button;
      drawer.showModal();
      drawer.scrollTop = 0;
    };
    wrapper.append(button, mark);
    return wrapper;
  });
  if (visible.length > visibleLimit) {
    const more = element('button', '显示更多职位', 'more');
    more.onclick = () => {
      const index = visibleLimit;
      visibleLimit += 40;
      render(true);
      list.querySelectorAll('.job')[index]?.focus();
    };
    buttons.push(more);
  }
  list.replaceChildren(...buttons);

}

async function search() {
  await sessionReady;
  activeRequest?.abort();
  const request = new AbortController();
  activeRequest = request;
  showList();
  const params = new URLSearchParams([...new FormData($('#filters'))].filter(([, value]) => value.trim() !== ''));
  $('#summary').textContent = '正在读取职位…';
  $('#source').textContent = '';
  $('#empty').hidden = true;
  $('#list').replaceChildren();
  $('#detail').hidden = true;
  try {
    const response = await fetch('/api/positions?' + params, {signal: request.signal});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (request !== activeRequest) return;
    jobs = data.jobs;
    visibleLimit = 40;
    hasFilters = [...params.values()].some(value => value.trim());
    $('#source').textContent = '来源 · ' + data.source;
    if (!hasFilters && !savedOnly) $('#subtitle').textContent = '国考与北京市考 · 共收录 ' + jobs.length.toLocaleString('zh-CN') + ' 个职位';
    render();
  } catch (error) {
    if (request.signal.aborted) return;
    jobs = [];
    $('#summary').textContent = '职位加载失败';
    empty('暂时无法读取职位库', '请检查本地服务和数据连接后重试。', '重新加载', search);
  }
}

function reset() {
  $('#filters').reset();
  updateExtraCount();
  search();
}

function showExtraFilters(expanded) {
  $('#filter-toggle').setAttribute('aria-expanded', expanded);
  $('#extra-filters').hidden = !expanded;
}

function updateExtraCount() {
  const count = [...document.querySelectorAll('#extra-filters [name]')].filter(input => input.value.trim()).length;
  $('#extra-count').hidden = count === 0;
  $('#extra-count').textContent = count ? '（' + count + '）' : '';
}

function switchView(saved) {
  savedOnly = saved;
  $('h1').textContent = saved ? '我的收藏' : '公务员职位库';
  $('#subtitle').textContent = saved ? savedCaption() : '国考与北京市考';
  $('#job-intent').hidden = saved;
  $('#personal').open = false;
  const url = new URL('/positions', location.origin);
  if (saved) url.searchParams.set('view', 'saved');
  else url.searchParams.delete('view');
  history.replaceState(null, '', url);
  reset();
}

$('#intent-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  const status = $('#intent-status');
  button.disabled = true;
  status.textContent = '正在识别筛选条件…';
  try {
    const response = await fetch('/api/positions/suggest', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: form.elements.question.value}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '');
    const fields = Object.entries(data.filters);
    for (const [name, value] of fields) $('#filters').elements.namedItem(name).value = value;
    status.textContent = fields.length
      ? '已填写识别到的条件。请核对全部筛选项，再点击查找职位。'
      : '未识别到可直接填写的条件，请手动筛选。';
  } catch (error) {
    status.textContent = error.message || '条件识别暂不可用，可以直接填写筛选条件。';
  } finally {
    button.disabled = false;
  }
});

$('#filters').onsubmit = event => {
  event.preventDefault();
  search();
};
for (const id of ['all', 'saved']) {
  $('#' + id).addEventListener('click', event => {
    if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    switchView(id === 'saved');
  });
}
$('#reset-filters').onclick = reset;
$('#filter-toggle').onclick = () => showExtraFilters($('#extra-filters').hidden);
$('#extra-filters').addEventListener('input', updateExtraCount);
$('#extra-filters').addEventListener('invalid', () => showExtraFilters(true), true);
updateExtraCount();

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !event.defaultPrevented) showList();
});
const linkedFilters = new URLSearchParams(location.hash.slice(1));
if (linkedFilters.has('assistant')) {
  for (const field of $('#filters').elements) {
    if (field.name && linkedFilters.has(field.name)) field.value = linkedFilters.get(field.name);
  }
  updateExtraCount();
  if (!$('#extra-count').hidden) showExtraFilters(true);
  history.replaceState(null, '', location.pathname + location.search);
} else if (!savedOnly) {
  const question = sessionStorage.getItem('assistant-position');
  if (question) {
    sessionStorage.removeItem('assistant-position');
    $('#job-intent').open = true;
    $('#intent-form').elements.question.value = question;
    $('#intent-form').requestSubmit();
  }
  const params = new URLSearchParams(sessionStorage.getItem('position-profile-draft') || '');
  sessionStorage.removeItem('position-profile-draft');
  for (const name of ['location', 'degree', 'major']) {
    if (params.has(name)) $('#filters').elements.namedItem(name).value = params.get(name).slice(0, 100);
  }
}
sessionReady.then(state => {
  owner = state.account;
  favoritesError = state.error?.message;
  favorites = state.keys || new Set();
  if (savedOnly) $('#subtitle').textContent = savedCaption();
  if (favoritesError) notify(favoritesError);
  search().then(() => {
    if (linkedFilters.has('detail') && jobs.length === 1 && jobs[0].code === linkedFilters.get('keyword')) {
      document.querySelector('#list .job')?.click();
    }
  });
});
