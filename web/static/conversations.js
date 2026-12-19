const guestPrefix = 'gongkaocha:guest-chat:';
const conflict = '会话已更新，请重新打开历史会话。';

export function historyStore(account) {
  const currentKey = 'gongkaocha:current:' + (account ? 'user:' + account : 'guest');
  async function api(path, options = {}) {
    const response = await fetch('/api/conversations' + path, {
      cache: 'no-store', ...options,
      headers: {'Content-Type': 'application/json', 'X-Active-Account': account},
    });
    if (response.status === 204) return;
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '会话操作失败。');
    return data;
  }

  function readGuest(id) {
    const value = localStorage.getItem(guestPrefix + id);
    if (!value) throw new Error('找不到这段会话。');
    return JSON.parse(value);
  }

  return {
    get current() { return sessionStorage.getItem(currentKey); },
    set current(id) {
      if (id) sessionStorage.setItem(currentKey, id);
      else sessionStorage.removeItem(currentKey);
    },
    async list() {
      if (account) return api('');
      return Object.keys(localStorage).filter(key => key.startsWith(guestPrefix))
        .map(key => readGuest(key.slice(guestPrefix.length)))
        .sort((a, b) => b.updated.localeCompare(a.updated));
    },
    async read(id) {
      return account ? api('/' + encodeURIComponent(id)) : readGuest(id);
    },
    async save(id, turn) {
      if (account) return api('/' + id, {method: 'PUT', body: JSON.stringify(turn)});
      return navigator.locks.request(guestPrefix + id, () => {
        const record = turn.version ? readGuest(id) : {
          id, title: turn.question.slice(0, 80), version: 0, turns: [],
        };
        if (record.version !== turn.version) throw new Error(conflict);
        if (turn.replace) record.turns.pop();
        record.turns.push({question: turn.question, answer: turn.answer, positions: turn.positions, citations: turn.citations});
        record.version++;
        record.count = record.turns.length;
        record.updated = new Date().toISOString();
        localStorage.setItem(guestPrefix + id, JSON.stringify(record));
        return record;
      });
    },
    async remove(item) {
      if (account) return api('/' + item.id + '?version=' + item.version, {method: 'DELETE'});
      await navigator.locks.request(guestPrefix + item.id, () => {
        if (readGuest(item.id).version !== item.version) throw new Error(conflict);
        localStorage.removeItem(guestPrefix + item.id);
      });
    },
  };
}
