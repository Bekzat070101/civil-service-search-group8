const $ = selector => document.querySelector(selector);
const small = matchMedia('(max-width: 760px)');
let favorites = new Set();
try {
  favorites = readFavorites();
} catch {
  $('#toast').textContent = '当前浏览器无法读取收藏';
}
let savedOnly = new URLSearchParams(location.search).get('view') === 'saved';
let jobs = [];
let selected = '';
let activeRequest;
let previousScroll = 0;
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
  $('#toast').textContent = message;
  toastTimer = setTimeout(() => { $('#toast').textContent = ''; }, 2200);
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
  if (document.body.classList.contains('reading')) {
    document.body.classList.remove('reading');
    window.scrollTo(0, previousScroll);
    $('#list [aria-current=true]')?.focus({preventScroll: true});
  }
}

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

function detail(job) {
  const panel = $('#detail');
  panel.hidden = false;
  const back = element('button', '← 返回职位列表', 'back');
  back.onclick = showList;
  const heading = element('div', null, 'row');
  const description = element('div');
  description.append(element('div', [job.agency, job.department].filter(Boolean).join(' · '), 'topline'), element('h2', job.title));
  const saved = favorites.has(jobId(job));
  const save = element('button', saved ? '★ 已收藏' : '☆ 收藏', 'save');
  save.setAttribute('aria-pressed', saved);
  save.onclick = () => {
    const next = new Set(favorites);
    if (saved) next.delete(jobId(job));
    else next.add(jobId(job));
    try {
      localStorage.setItem(favoritesStorageKey, JSON.stringify([...next]));
    } catch {
      notify('当前浏览器无法保存收藏');
      return;
    }
    favorites = next;
    notify(saved ? '已取消收藏' : '已收藏到当前浏览器');
    if (savedOnly && saved) showList();
    render(true);
    if (!savedOnly) $('.save')?.focus({preventScroll: true});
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
  const scroll = panel.scrollTop;
  panel.replaceChildren(back, heading, metadata(job), element('p', job.project, 'sub'),
    element('p', '职位代码  ' + job.code, 'sub'));
  if (job.category || job.rank) {
    panel.append(element('p', [job.category, job.rank].filter(Boolean).join(' · '), 'sub'));
  }
  panel.append(duties, requirements, evidence);
  panel.scrollTop = scroll;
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
  const visible = jobs.filter(job => !savedOnly || favorites.has(jobId(job)));
  $('#count').textContent = favorites.size;
  $('#all').setAttribute('aria-current', savedOnly ? 'false' : 'page');
  $('#saved').setAttribute('aria-current', savedOnly ? 'page' : 'false');
  $('#summary').textContent = (savedOnly ? '已收藏' : '共找到') + ' ' + visible.length + ' 个职位';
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
  const current = visible.find(job => jobId(job) === selected) || visible[0];
  selected = jobId(current);
  const list = $('#list');
  const scroll = list.scrollTop;
  const buttons = visible.slice(0, visibleLimit).map(job => {
    const button = element('button', null, 'job');
    button.setAttribute('aria-current', job === current);
    const top = element('div', [job.agency, job.department].filter(Boolean).join(' · '), 'topline');
    if (favorites.has(jobId(job))) top.append(element('span', '★'));
    button.append(top, element('strong', job.title), metadata(job));
    button.onclick = () => {
      selected = jobId(job);
      list.querySelector('[aria-current=true]')?.setAttribute('aria-current', false);
      button.setAttribute('aria-current', true);
      detail(job);
      $('#detail').scrollTop = 0;
      if (small.matches) {
        previousScroll = window.scrollY;
        document.body.classList.add('reading');
        window.scrollTo(0, 0);
        $('#detail').focus({preventScroll: true});
      }
    };
    return button;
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
  list.scrollTop = preserveScroll ? scroll : 0;
  detail(current);
  if (!preserveScroll) $('#detail').scrollTop = 0;
}

async function search() {
  activeRequest?.abort();
  const request = new AbortController();
  activeRequest = request;
  showList();
  const params = new URLSearchParams([...new FormData($('#filters'))].filter(([, value]) => value.trim() !== ''));
  $('#summary').textContent = '正在读取职位…';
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
    selected = '';
    $('#source').textContent = data.source;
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
  $('#job-intent').hidden = saved;
  const url = new URL(location.href);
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
small.addEventListener('change', showList);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !event.defaultPrevented) showList();
});
if (!savedOnly) {
  const params = new URLSearchParams(sessionStorage.getItem('position-profile-draft') || '');
  sessionStorage.removeItem('position-profile-draft');
  for (const name of ['location', 'degree', 'major']) {
    if (params.has(name)) $('#filters').elements.namedItem(name).value = params.get(name).slice(0, 100);
  }
}
search();
