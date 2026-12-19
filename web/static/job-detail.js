const $ = selector => document.querySelector(selector);
const drawer = $('#drawer');
let trigger;
let toastTimer;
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
  else $('#filters input')?.focus({preventScroll: true});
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

function detail(job, mark, favorites) {
  const panel = $('#detail');
  panel.hidden = false;
  const back = element('button', $('#ask') ? '← 返回对话' : '← 返回职位列表', 'back');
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
