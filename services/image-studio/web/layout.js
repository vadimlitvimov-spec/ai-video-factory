'use strict';
// Segmented buttons mirror hidden selects: app.js keeps reading and restoring the selects as before.
(() => {
  const groups = Array.from(document.querySelectorAll('[data-seg]'));
  function syncSegments() {
    for (const group of groups) {
      const value = document.getElementById(group.dataset.seg).value;
      for (const button of group.querySelectorAll('button[data-value]')) {
        const on = button.dataset.value === value;
        button.classList.toggle('on', on); button.setAttribute('aria-pressed', String(on));
      }
    }
  }
  for (const group of groups) {
    group.addEventListener('click', event => {
      const button = event.target.closest('button[data-value]'); if (!button) return;
      const select = document.getElementById(group.dataset.seg);
      if (select.value !== button.dataset.value) { select.value = button.dataset.value; select.dispatchEvent(new Event('change', { bubbles: true })); }
      syncSegments();
    });
  }
  window.syncSegments = syncSegments;
  syncSegments();

  document.getElementById('prompt').addEventListener('keydown', event => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); document.getElementById('generation-form').requestSubmit(); }
  });

  const advanced = document.getElementById('advanced');
  try { advanced.open = localStorage.getItem('imagegen-advanced-open') === '1'; } catch { /* Private mode can disable preferences. */ }
  advanced.addEventListener('toggle', () => { try { localStorage.setItem('imagegen-advanced-open', advanced.open ? '1' : '0'); } catch { /* Ignore. */ } });
})();
