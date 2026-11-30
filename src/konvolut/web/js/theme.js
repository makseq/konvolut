// The colour scheme chosen in the header (Header.js), put on the page before its first paint: this is a
// classic script loaded before the stylesheet, so the page never shows the other scheme for a moment.
// Light or Dark is set on <html> as data-theme; without it (Auto) the stylesheet follows the system.
// The storage key is the one store.js names THEME_KEY.
try {
  const theme =localStorage.getItem('konvolut.theme');
  if (theme === 'light' || theme === 'dark') document.documentElement.setAttribute('data-theme', theme);
} catch (e) {}
