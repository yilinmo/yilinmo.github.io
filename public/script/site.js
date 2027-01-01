(function () {
  'use strict';

  function updateThemeButton(theme) {
    var btn = document.getElementById('theme-toggle');
    if (!btn) return;
    var label = btn.querySelector('.theme-toggle-label');
    if (theme === 'dark') {
      btn.setAttribute('aria-label', 'Switch to light theme');
      btn.setAttribute('aria-pressed', 'true');
      if (label) label.textContent = 'Light';
    } else {
      btn.setAttribute('aria-label', 'Switch to dark theme');
      btn.setAttribute('aria-pressed', 'false');
      if (label) label.textContent = 'Dark';
    }
  }

  function initThemeToggle() {
    var root = document.documentElement;
    var current = root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    root.setAttribute('data-theme', current);
    updateThemeButton(current);

    var btn = document.getElementById('theme-toggle');
    if (!btn) return;
    btn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try {
        localStorage.setItem('site-theme', next);
      } catch (e) {
        // Ignore storage restrictions
      }
      updateThemeButton(next);
    });
  }

  function initPublicationFilter() {
    var controls = document.getElementById('pub-controls');
    if (!controls) return;

    var searchInput = document.getElementById('pub-search');
    var buttons = controls.querySelectorAll('.pub-filter-btn');
    var sections = document.querySelectorAll('.pub-section');
    var countEl = document.getElementById('pub-count');
    var emptyEl = document.getElementById('pub-empty');
    var activeCat = 'all';

    function applyFilter() {
      var query = searchInput ? searchInput.value.trim().toLowerCase() : '';
      var totalVisible = 0;

      sections.forEach(function (sec) {
        var cat = sec.getAttribute('data-category');
        var catMatch = activeCat === 'all' || cat === activeCat;
        var items = sec.querySelectorAll('.pub-list > li');
        var secVisible = 0;

        items.forEach(function (li) {
          var text = (li.textContent || '').toLowerCase();
          var show = catMatch && (!query || text.indexOf(query) !== -1);
          li.hidden = !show;
          if (show) {
            secVisible += 1;
            totalVisible += 1;
          }
        });

        sec.hidden = !catMatch || secVisible === 0;
        var secCount = sec.querySelector('.pub-section-count');
        if (secCount) {
          secCount.textContent = String(secVisible);
        }
      });

      if (countEl) {
        countEl.textContent = totalVisible + (totalVisible === 1 ? ' publication' : ' publications');
      }
      if (emptyEl) {
        emptyEl.hidden = totalVisible !== 0;
      }
    }

    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        activeCat = btn.getAttribute('data-filter') || 'all';
        buttons.forEach(function (b) {
          var isSel = b === btn;
          b.classList.toggle('active', isSel);
          b.setAttribute('aria-pressed', isSel ? 'true' : 'false');
        });
        applyFilter();
      });
    });

    if (searchInput) {
      searchInput.addEventListener('input', applyFilter);
    }

    applyFilter();
  }

  function init() {
    initThemeToggle();
    initPublicationFilter();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
