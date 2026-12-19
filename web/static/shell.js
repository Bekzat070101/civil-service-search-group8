const favoritesStorageKey = 'zhixiang:saved:v1';

function readFavorites() {
  const saved = JSON.parse(localStorage.getItem(favoritesStorageKey) || '[]');
  return new Set(saved);
}

const sessionReady = fetch('/api/account/state', {cache: 'no-store'})
  .then(async response => {
    if (!response.ok) throw new Error('暂时无法读取账号收藏，请检查服务后刷新。');
    const state = await response.json();
    const keys = state.account ? new Set(state.favorites.map(key => JSON.stringify(key))) : readFavorites();
    document.querySelector('#count').textContent = keys.size;
    return {account: state.account, keys};
  }).catch(error => {
    document.querySelector('#count').hidden = true;
    return {error};
  });

const accountEvent = 'gongkaocha:session-change';
function accountChanged() {
  sessionStorage.removeItem('position-profile-draft');
  localStorage.setItem(accountEvent, String(Date.now()));
}
window.addEventListener('storage', event => {
  if (event.key === accountEvent || event.key === favoritesStorageKey) location.reload();
});
window.addEventListener('pageshow', event => {
  if (event.persisted) location.reload();
});

document.querySelectorAll('header details').forEach(menu => {
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !menu.open) return;
    event.preventDefault();
    menu.open = false;
    menu.querySelector('summary').focus();
  });
});

(() => {
  const motion = matchMedia('(prefers-reduced-motion: no-preference) and (pointer: fine)');
  const heading = document.querySelector('.heading');
  if (!heading) return;
  heading.addEventListener('pointermove', event => {
    if (!motion.matches) return;
    const bounds = heading.getBoundingClientRect();
    heading.style.setProperty('--dx', ((event.clientX - bounds.left) / bounds.width - .5) * 14 + 'px');
    heading.style.setProperty('--dy', ((event.clientY - bounds.top) / bounds.height - .5) * 8 + 'px');
  });
  heading.addEventListener('pointerleave', () => {
    heading.style.removeProperty('--dx');
    heading.style.removeProperty('--dy');
  });
  document.querySelector('#list')?.addEventListener('pointermove', event => {
    const row = event.target.closest('.job');
    if (row && motion.matches) row.style.setProperty('--spot', (event.clientX - row.getBoundingClientRect().left) + 'px');
  });
})();
