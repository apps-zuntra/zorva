// Keyboard support for floating menus: arrows, Home/End, type-ahead, Esc. Items are [role^=menuitem] in the container.
export function menuKeyDown(e, onClose, focusBack) {
  const root = e.currentTarget;
  const items = [...root.querySelectorAll('[role^="menuitem"]')].filter((n) => !n.disabled);
  if (!items.length) return;
  const i = items.indexOf(document.activeElement);
  const go = (n) => { e.preventDefault(); items[(n + items.length) % items.length].focus(); };
  if (e.key === "ArrowDown") go(i + 1);
  else if (e.key === "ArrowUp") go(i < 0 ? items.length - 1 : i - 1);
  else if (e.key === "Home") go(0);
  else if (e.key === "End") go(items.length - 1);
  else if (e.key === "Escape") { e.stopPropagation(); onClose(); focusBack?.focus(); }
  else if (e.key.length === 1 && /\S/.test(e.key) && !e.metaKey && !e.ctrlKey) {
    const k = e.key.toLowerCase();
    const start = i + 1;
    for (let j = 0; j < items.length; j++) {
      const it = items[(start + j) % items.length];
      if (it.textContent.trim().toLowerCase().startsWith(k)) { it.focus(); break; }
    }
  }
}
