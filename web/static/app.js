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
let hasFilters = false;
let visibleLimit = 40;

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
      detail(job, mark, favorites);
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


  const url = new URL('/positions', location.origin);
  if (saved) url.searchParams.set('view', 'saved');
  else url.searchParams.delete('view');
  history.replaceState(null, '', url);
  reset();
}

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

const majorInput = $('#filters input[name=major]');
const majorMenu = $('#job-major-options');
const degreeSelect = $('#filters select[name=degree]');
let catalogRequest;
function hideMajors(){ majorMenu.hidden=true; }
async function suggestMajors() {
  const query=majorInput.value.trim().toLowerCase();
  if(!query) return hideMajors();
  catalogRequest ??= fetch('/api/majors').then(r=>{
    if(!r.ok) throw new Error();
    return r.json();
  });
  let catalog;
  try { catalog=await catalogRequest; }
  catch { catalogRequest=null; hideMajors(); notify('专业目录暂不可用，仍可直接搜索'); return; }
  if(document.activeElement!==majorInput || query!==majorInput.value.trim().toLowerCase()) return;
  const level=['硕士','博士'].includes(degreeSelect.value)?'研究生':degreeSelect.value;
  const rank=m=>[m.name,m.code.toLowerCase()].includes(query)?0:1;
  const rows=catalog.filter(m=>(!level||m.level===level) && (m.name+' '+m.code).toLowerCase().includes(query))
    .sort((a,b)=>rank(a)-rank(b)).slice(0,12);
  majorMenu.replaceChildren(...rows.map(m=>{
    const option=element('button');
    option.type='button';
    option.append(element('span',m.name),element('small',m.level+' · '+m.code));
    option.onclick=()=>{
      majorInput.value=m.code;
      majorInput.focus();
      hideMajors();
    };
    return option;
  }));
  if(!rows.length) majorMenu.textContent='目录未匹配，仍可按原文搜索';
  majorMenu.hidden=false;
  majorMenu.scrollTop=0;
}
majorInput.oninput=suggestMajors;
majorInput.onfocus=()=>{if(!majorInput.value.match(/^[0-9]/)) suggestMajors();};
majorInput.closest('.job-major').addEventListener('keydown',e=>{
  if(e.isComposing || majorMenu.hidden) return;
  if(e.key==='Escape'){e.preventDefault();majorInput.focus();hideMajors();}
  if(e.key==='ArrowDown'){e.preventDefault();(e.target===majorInput?majorMenu.firstElementChild:e.target.nextElementSibling)?.focus();}
  if(e.key==='ArrowUp' && e.target!==majorInput){e.preventDefault();(e.target.previousElementSibling||majorInput).focus();}
});
document.addEventListener('click',e=>{if(!e.target.closest('.job-major')) hideMajors();});
document.addEventListener('focusin',e=>{if(!e.target.closest('.job-major')) hideMajors();});
$('#filters').addEventListener('submit',hideMajors);
$('#filters').addEventListener('reset',hideMajors);
