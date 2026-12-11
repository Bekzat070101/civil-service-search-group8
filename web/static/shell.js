const favoritesStorageKey = 'zhixiang:saved:v1';

function readFavorites() {
  const saved = JSON.parse(localStorage.getItem(favoritesStorageKey) || '[]');
  return new Set(saved);
}

(() => {
  const menu = document.querySelector('#announcements');
  try {
    document.querySelector('#count').textContent = readFavorites().size;
  } catch {
    document.querySelector('#count').hidden = true;
  }
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !menu.open) return;
    event.preventDefault();
    menu.open = false;
    menu.querySelector('summary').focus();
  });
})();
