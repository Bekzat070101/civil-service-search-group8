import {historyStore} from './conversations.js';

const ask = document.querySelector('#ask');
const question = ask.querySelector('textarea');
const conversation = document.querySelector('#conversation');
const messages = document.querySelector('#messages');
const choices = document.querySelector('#choices');
const chatStatus = document.querySelector('#chat-status');
const send = ask.querySelector('[type="submit"]');
const stopButton = document.querySelector('#stop');
const webSearch = ask.querySelector('#web-search');
const turns = [];
let activeChat;
let store;
let chatId;
let version = 0;
const panel = document.querySelector('#history-panel');
const list = document.querySelector('#history-list');
const search = document.querySelector('#history-search');
const historyStatus = document.querySelector('#history-status');
const openHistory = document.querySelector('#open-history');
const newChat = document.querySelector('#new-chat');
let records = [];

document.querySelectorAll('.examples button').forEach(button => {
  button.addEventListener('click', () => {
    question.value = button.textContent.trim();
    question.setCustomValidity('');
    question.focus();
  });
});
question.addEventListener('input', () => question.setCustomValidity(''));
question.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask.requestSubmit(send);
  }
});

async function readReply(payload, signal, append) {
  const {account} = await sessionReady;
  const response = await fetch('/api/chat/stream', {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Active-Account': account || ''},
    body: JSON.stringify(payload), signal,
  });
  if (!response.ok) {
    const data = await response.json();
    throw new Error(typeof data.detail === 'string' ? data.detail : '请检查问题长度后重试。');
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) throw new Error('回复中断，请重试。');
    const lines = (buffer + chunk.value).split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.trim()) continue;
      const part = JSON.parse(line);
      if (part.error) throw new Error(part.error);
      if (part.done) return;
      if (part.status) chatStatus.textContent = part.status;
      if (part.text || part.citations) append(part.text || "", part.positions, part.citations);
    }
  }
}

function setBusy(busy) {
  webSearch.disabled = busy;
  stopButton.hidden = !busy;
  send.hidden = busy;
  choices.hidden = busy;
  messages.setAttribute('aria-busy', String(busy));
}

function positionLink(filters, saved, detail) {
  const params = new URLSearchParams(filters);
  params.set('assistant', '1');
  if (detail) params.set('detail', '1');
  const link = document.createElement('a');
  link.href = '/positions' + (saved ? '?view=saved' : '') + '#' + params;
  link.target = '_blank';
  link.rel = 'noopener';
  return link;
}

function drawCitations(answer, citations) {
  answer.parentElement.querySelectorAll('.policy-sources').forEach(node => node.remove());
  for (const web of [true, false]) {
    drawSourceGroup(answer, citations?.filter(item => (item.mode === 'web') === web));
  }
}

function drawSourceGroup(answer, citations) {
  if (!citations?.length) return;
  const panel = document.createElement('div');
  panel.className = 'policy-sources';
  const heading = document.createElement('b');
  heading.textContent = (citations[0].mode === 'web' ? '网页来源 · ' : '政策依据 · ') + citations.length + ' 条';
  panel.append(heading);
  citations.forEach((item, index) => {
    if (item.mode === 'web') {
      let url;
      try { url = new URL(item.url); } catch { return; }
      if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return;
      const link = document.createElement('a');
      link.className = 'web-source';
      link.href = url.href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = item.title + ' ↗';
      const host = document.createElement('small');
      host.textContent = url.hostname;
      link.append(host);
      panel.append(link);
      return;
    }
    const details = document.createElement('details');
    details.open = index === 0;
    const title = document.createElement('summary');
    title.textContent = item.title;
    const meta = document.createElement('small');
    meta.textContent = [item.section, item.page && '第 ' + item.page + ' 页',
      item.mode === 'keyword' ? '仅关键词检索' : '混合检索'].filter(Boolean).join(' · ');
    const quote = document.createElement('blockquote');
    quote.textContent = item.quote;
    details.append(title, meta, quote);
    if (/^https?:\/\//i.test(item.url)) {
      const link = document.createElement('a');
      link.href = item.url + (item.page ? '#page=' + item.page : '');
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = '查看官方原文 ↗';
      details.append(link);
    }
    panel.append(details);
  });
  answer.after(panel);
}

function drawAnswer(answer, turn) {
  answer.replaceChildren();
  let offset = 0;
  for (const result of turn.positions || []) {
    answer.append(turn.answer.slice(offset, result.start));
    offset = result.start + result.length;
    const lines = turn.answer.slice(result.start, offset).trimEnd().split('\n');
    const box = document.createElement('span');
    box.className = 'position-results';
    const heading = document.createElement('b');
    heading.textContent = lines.splice(0, lines.length - result.keys.length).join('\n');
    box.append(heading);
    result.keys.forEach(([project, agency, keyword], index) => {
      const link = positionLink({project, agency, keyword}, false, true);
      link.textContent = lines[index];
      box.append(link);
    });
    const all = positionLink(result.filters, result.favorites, false);
    all.textContent = '查看全部匹配职位 ↗';
    box.append(all);
    answer.append(box);
  }
  answer.append(turn.answer.slice(offset));
  drawCitations(answer, turn.citations);
}

function renderTurn(turn) {
  conversation.hidden = false;
  conversation.closest('main').classList.add('chatting');
  const article = document.createElement('article');
  const prompt = document.createElement('p');
  prompt.className = 'user-message';
  prompt.textContent = turn.question;
  const label = document.createElement('strong');
  label.textContent = '✦ 考公查AI助手';
  const answer = document.createElement('p');
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'copy-answer';
  copy.textContent = '复制回答';
  copy.onclick = async () => {
    const links = (turn.citations || []).map(item => item.title + ' ' + item.url);
    try {
      await navigator.clipboard.writeText([turn.answer, ...links].join('\n'));
      copy.textContent = '已复制';
    } catch {
      copy.textContent = '请手动复制';
    }
    setTimeout(() => { copy.textContent = '复制回答'; }, 1800);
  };
  article.append(prompt, copy, label, answer);
  messages.append(article);
  drawAnswer(answer, turn);
  question.placeholder = '继续提问';
  return answer;
}

function updateActions(text) {
  const unsupported = text.length > 200 || text.length < 2;
  document.querySelector('#find-position').hidden = unsupported || Boolean(turns.at(-1)?.positions?.length);
  document.querySelector('#find-policy').hidden = unsupported;
}

async function reply(text, previous = null) {
  const controller = new AbortController();
  activeChat = controller;
  const history = turns.filter(turn => turn.complete).slice(-4)
    .map(turn => {
      const result = turn.positions?.length === 1 ? turn.positions[0] : null;
      const filters = result ? {...result.filters, favorites: result.favorites} : null;
      const policyProjects = [...new Set((turn.citations || []).filter(item => item.mode !== "web").map(item => item.project))];
      return {question: turn.question, answer: turn.answer.slice(0, 8000), filters, policy_projects: policyProjects};
    });
  const turn = {question: text, answer: '', complete: false, positions: [], citations: []};
  turns.push(turn);
  const answer = renderTurn(turn);
  openHistory.disabled = true;
  chatStatus.textContent = '正在生成回答…';
  setBusy(true);
  window.scrollTo(0, document.documentElement.scrollHeight);
  try {
    await readReply({question: text, history, web_search: {auto: null, web: true, local: false}[webSearch.value]}, controller.signal, (delta, positions, citations) => {
      if (controller.signal.aborted) return;
      const atBottom = document.documentElement.scrollHeight - innerHeight - scrollY < 100;
      if (positions) turn.positions.push({...positions, start: turn.answer.length, length: delta.length});
      if (citations) turn.citations.push(...citations);
      turn.answer += delta;
      if (positions || citations) drawAnswer(answer, turn);
      else answer.append(delta);
      chatStatus.textContent = '';
      if (atBottom) window.scrollTo(0, document.documentElement.scrollHeight);
    });
    if (activeChat !== controller || controller.signal.aborted) return;
    stopButton.hidden = true;
    newChat.disabled = true;
    chatStatus.textContent = '正在保存…';
    const id = chatId || crypto.randomUUID();
    const result = await store.save(id, {
      version, question: text, answer: turn.answer, positions: turn.positions, citations: turn.citations, replace: Boolean(previous?.complete),
    });
    chatId = id;
    version = result.version;
    turn.complete = true;
    store.current = id;
    chatStatus.textContent = '';
  } catch (error) {
    if (activeChat !== controller) return;
    if (previous?.complete && !turn.complete) {
      turns[turns.length - 1] = previous;
      drawAnswer(answer, previous);
      Object.assign(turn, previous);
    }
    chatStatus.textContent = controller.signal.aborted ? '已停止生成。'
      : error instanceof TypeError ? '连接中断，请检查网络后重试。' : error.message;
  } finally {
    if (activeChat === controller) {
      activeChat = null;
      setBusy(false);
      openHistory.disabled = false;
      newChat.disabled = false;
      updateActions(text);
    }
  }
}

ask.addEventListener('submit', event => {
  event.preventDefault();
  if (activeChat || send.disabled) return;
  const text = question.value.trim();
  if (!text) {
    question.setCustomValidity('请输入问题');
    question.reportValidity();
    return;
  }
  question.value = '';
  reply(text);
});
stopButton.onclick = () => activeChat?.abort();
document.querySelector('#retry').onclick = () => {
  const last = turns.pop();
  messages.lastElementChild.remove();
  reply(last.question, last);
};
function resetChat() {
  webSearch.value = 'auto';
  chatId = null;
  version = 0;
  activeChat?.abort();
  activeChat = null;
  turns.length = 0;
  messages.replaceChildren();
  chatStatus.textContent = '';
  setBusy(false);
  conversation.hidden = true;
  conversation.closest('main').classList.remove('chatting');
  question.value = '';
  question.placeholder = '输入你的招考或报考问题';
  question.setCustomValidity('');
  openHistory.disabled = false;
}

newChat.onclick = () => {
  resetChat();
  store.current = null;
  question.focus();
};
document.querySelector('#find-position').onclick = () => {
  sessionStorage.setItem('assistant-position', turns.at(-1).question);
  location.assign('/positions');
};
document.querySelector('#find-policy').onclick = () => {
  sessionStorage.setItem('assistant-policy', turns.at(-1).question);
  location.assign('/documents?view=answer');
};

function showRecords() {
  list.replaceChildren();
  const filter = search.value.trim().toLowerCase();
  for (const item of records) {
    if (!item.title.toLowerCase().includes(filter)) continue;
    const row = document.createElement('div');
    const view = document.createElement('button');
    const title = document.createElement('strong');
    const meta = document.createElement('small');
    title.textContent = item.title;
    const date = new Date(item.updated).toLocaleString('zh-CN', {dateStyle: 'medium', timeStyle: 'short'});
    meta.textContent = date + ' · ' + item.count + ' 轮' + (item.id === chatId ? ' · 当前会话' : '');
    view.append(title, meta);
    view.onclick = () => loadChat(item.id);
    const remove = document.createElement('button');
    remove.textContent = '删除';
    remove.setAttribute('aria-label', '删除会话 ' + item.title);
    remove.onclick = async () => {
      if (!confirm('确定删除「' + item.title + '」及全部问答吗？')) return;
      remove.disabled = true;
      try {
        await store.remove(item);
        if (item.id === chatId) {
          resetChat();
          store.current = null;
        }
        records = records.filter(record => record.id !== item.id);
        showRecords();
      } catch (error) {
        historyStatus.textContent = error.message;
        remove.disabled = false;
      }
    };
    row.append(view, remove);
    list.append(row);
  }
  historyStatus.textContent = list.childElementCount ? '' : filter ? '没有匹配的会话' : '暂无历史会话，完成一次问答后会自动保存。';
}

let loading = false;
async function loadChat(id) {
  if (loading || activeChat) return;
  loading = true;
  send.disabled = true;
  list.inert = true;
  historyStatus.textContent = '正在读取对话…';
  try {
    const record = await store.read(id);
    resetChat();
    chatId = id;
    store.current = id;
    version = record.version;
    for (const exchange of record.turns) {
      const turn = {...exchange, complete: true};
      turns.push(turn);
      renderTurn(turn);
    }
    updateActions(turns.at(-1).question);
    panel.close();
    window.scrollTo(0, document.documentElement.scrollHeight);
  } catch (error) {
    historyStatus.textContent = error.message;
    if (!panel.open) {
      store.current = null;
      panel.showModal();
    }
  } finally {
    send.disabled = false;
    list.inert = false;
    loading = false;
  }
}

openHistory.onclick = async () => {
  list.replaceChildren();
  search.value = '';
  search.disabled = true;
  historyStatus.textContent = '正在读取历史会话…';
  panel.showModal();
  try {
    records = await store.list();
    search.disabled = false;
    showRecords();
  } catch (error) {
    historyStatus.textContent = error.message;
  }
};
search.oninput = showRecords;
document.querySelector('#close-history').onclick = () => panel.close();
panel.addEventListener('click', event => {
  if (event.target === panel && event.clientX < panel.getBoundingClientRect().left) panel.close();
});

send.disabled = openHistory.disabled = true;
sessionReady.then(async state => {
  if (state.error) {
    openHistory.disabled = false;
    openHistory.onclick = () => location.reload();
    openHistory.textContent = '账号状态读取失败，点击重试';
    return;
  }
  store = historyStore(state.account);
  document.querySelector('#history-scope').textContent = state.account
    ? '已保存至账号 ' + state.account
    : '访客会话仅保存在此浏览器中，使用此浏览器的人都可以查看。';
  if (store.current) await loadChat(store.current);
  send.disabled = openHistory.disabled = false;
});
