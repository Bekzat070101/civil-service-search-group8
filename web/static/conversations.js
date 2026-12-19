export function historyStore(account) {
  if (!account) throw new Error('请先登录');
  const currentKey = 'gongkaocha:current:user:' + account;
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

  return {
    get current() { return sessionStorage.getItem(currentKey); },
    set current(id) {
      if (id) sessionStorage.setItem(currentKey, id);
      else sessionStorage.removeItem(currentKey);
    },
    async list() { return api(''); },
    async read(id) { return api('/' + encodeURIComponent(id)); },
    async save(id, turn) {
      return api('/' + id, {method:'PUT', body:JSON.stringify(turn)});
    },
    async remove(item) {
      return api('/' + item.id + '?version=' + item.version, {method:'DELETE'});
    },
  };
}
