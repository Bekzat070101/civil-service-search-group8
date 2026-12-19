const form = document.querySelector('#document-form');
const statusLine = document.querySelector('#document-status');
const results = document.querySelector('#document-results');
let activeRequest;
const modes = {keyword: '关键词检索', semantic: '语义检索', hybrid: '混合检索'};
const policyMessages = {
  answered: '找到以下政策依据',
  insufficient_evidence: '现有公文片段不足以回答，需核对官方公文',
  invalid_evidence: '回答引用未通过原文校验，请核对候选公文',
  generator_unavailable: '问答模型暂不可用，仍可核对候选公文',
};

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function citation(item, quote = item.text) {
  const card = element('article', '');
  const position = item.page ? item.section + ' · 第 ' + item.page + ' 页' : item.section;
  const source = element('a', '查看官方原文 ↗');
  source.href = item.page ? item.url + '#page=' + item.page : item.url;
  source.target = '_blank';
  source.rel = 'noopener';
  card.append(element('h2', item.title), element('p', position), element('p', quote), source);
  return card;
}

function showPolicy(data) {
  const cards = data.status === 'answered'
    ? data.excerpts.map(excerpt => citation(excerpt.citation, excerpt.quote))
    : data.candidates.map(item => citation(item));
  results.replaceChildren(...cards);
  const suffix = data.retrieval_mode === 'keyword' ? ' · 使用关键词检索' : '';
  statusLine.textContent = policyMessages[data.status] + suffix;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  activeRequest?.abort();
  const request = new AbortController();
  activeRequest = request;
  results.replaceChildren();
  statusLine.textContent = form.dataset.view === 'answer' ? '正在检索并核对原文…' : '正在检索公文…';
  results.setAttribute('aria-busy', 'true');
  try {
    const params = new URLSearchParams(new FormData(form));
    const asking = form.dataset.view === 'answer';
    const response = asking
      ? await fetch('/api/policy/answer', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, signal: request.signal,
        body: JSON.stringify({project: params.get('project'), question: params.get('q')}),
      })
      : await fetch('/api/documents?' + params, {signal: request.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '');
    if (activeRequest !== request) return;
    if (asking) {
      showPolicy(data);
      return;
    }
    results.replaceChildren(...data.results.map(item => citation(item)));
    const mode = data.mode !== data.effective_mode
      ? '语义索引暂不可用，已切换到关键词检索'
      : modes[data.effective_mode];
    statusLine.textContent = mode + (data.results.length
      ? ' · 找到 ' + data.results.length + ' 条公文片段'
      : ' · 未找到相关片段');
  } catch (error) {
    if (!request.signal.aborted) statusLine.textContent = error.message || '公文检索暂时不可用，请稍后重试。';
  } finally {
    if (activeRequest === request) {
      results.removeAttribute('aria-busy');
      [...results.children].forEach((card, i) => card.style.setProperty('--delay', i * 55 + 'ms'));
    }
  }
});

if (form.dataset.view === 'answer') {
  const draft = sessionStorage.getItem('assistant-policy');
  if (draft) {
    sessionStorage.removeItem('assistant-policy');
    form.elements.q.value = draft;
    form.elements.project.focus();
    statusLine.textContent = '请确认招录项目，再查找政策依据。';
  }
}
