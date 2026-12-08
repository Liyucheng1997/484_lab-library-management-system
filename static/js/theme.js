// 在页面渲染前设置深浅色，避免闪一下。存过的选择优先，否则跟随系统。
(function () {
  var saved = null;
  try { saved = localStorage.getItem('library-theme'); } catch (e) {}
  var dark = saved ? saved === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
  if (dark) document.documentElement.setAttribute('data-theme', 'dark');
})();
