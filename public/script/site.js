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

  function formatScholarMetrics() {
    var el = document.getElementById('scholar-total-cites');
    if (!el) return;
    var n = parseInt((el.textContent || '').replace(/[^\d]/g, ''), 10);
    if (!isNaN(n) && n >= 1000) {
      el.textContent = n.toLocaleString('en-US');
    }
  }

  function initPublicationFilter() {
    var controls = document.getElementById('pub-controls');
    if (!controls) return;

    var searchInput = document.getElementById('pub-search');
    var clearBtn = document.getElementById('pub-search-clear');
    var tabs = Array.prototype.slice.call(controls.querySelectorAll('.ribbon-tab'));
    var sortButtons = Array.prototype.slice.call(controls.querySelectorAll('.ribbon-sort-btn'));
    var sections = Array.prototype.slice.call(document.querySelectorAll('.bib-section'));
    var countEl = document.getElementById('pub-count');
    var emptyEl = document.getElementById('pub-empty');
    var activeCat = 'all';
    var activeSort = 'year';

    function formatWorkCount(n) {
      var padded = n < 10 ? '0' + n : String(n);
      return padded + (n === 1 ? ' work' : ' works');
    }

    function applySort() {
      sections.forEach(function (sec) {
        var list = sec.querySelector('.bib-list');
        if (!list) return;
        var items = Array.prototype.slice.call(list.children);
        items.sort(function (a, b) {
          if (activeSort === 'citations') {
            var ca = parseInt(a.getAttribute('data-citations') || '0', 10);
            var cb = parseInt(b.getAttribute('data-citations') || '0', 10);
            if (cb !== ca) return cb - ca;
            var ya = parseInt(a.getAttribute('data-year') || '0', 10);
            var yb = parseInt(b.getAttribute('data-year') || '0', 10);
            if (yb !== ya) return yb - ya;
          }
          var ia = parseInt(a.getAttribute('data-orig-index') || '0', 10);
          var ib = parseInt(b.getAttribute('data-orig-index') || '0', 10);
          return ia - ib;
        });
        items.forEach(function (li) { list.appendChild(li); });
      });
    }

    function applyFilter() {
      var query = searchInput ? searchInput.value.trim().toLowerCase() : '';
      if (clearBtn) {
        clearBtn.classList.toggle('visible', query.length > 0);
      }

      var totalVisible = 0;

      sections.forEach(function (sec) {
        var cat = sec.getAttribute('data-category');
        var catMatch = activeCat === 'all' || cat === activeCat;
        var items = Array.prototype.slice.call(sec.querySelectorAll('.bib-list > li'));
        var secVisible = 0;

        items.forEach(function (li) {
          var text = (li.textContent || '').toLowerCase();
          var show = catMatch && (!query || text.indexOf(query) !== -1);
          li.hidden = !show;
          if (show) {
            secVisible += 1;
            totalVisible += 1;
            var idxEl = li.querySelector('.bib-index');
            if (idxEl) {
              idxEl.textContent = '#' + (secVisible < 10 ? '0' + secVisible : String(secVisible));
            }
          }
        });

        sec.hidden = !catMatch || secVisible === 0;
        var secCount = sec.querySelector('.bib-section-count');
        if (secCount) {
          secCount.textContent = formatWorkCount(secVisible);
        }
      });

      if (countEl) {
        countEl.textContent = totalVisible + (totalVisible === 1 ? ' publication' : ' publications');
      }
      if (emptyEl) {
        emptyEl.hidden = totalVisible !== 0;
      }
    }

    tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        activeCat = btn.getAttribute('data-filter') || 'all';
        tabs.forEach(function (b) {
          var isSel = b === btn;
          b.classList.toggle('active', isSel);
          b.setAttribute('aria-pressed', isSel ? 'true' : 'false');
        });
        applyFilter();
      });
    });

    sortButtons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        activeSort = btn.getAttribute('data-sort') || 'year';
        sortButtons.forEach(function (b) {
          var isSel = b === btn;
          b.classList.toggle('active', isSel);
          b.setAttribute('aria-pressed', isSel ? 'true' : 'false');
        });
        applySort();
        applyFilter();
      });
    });

    if (searchInput) {
      searchInput.addEventListener('input', applyFilter);
      searchInput.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') {
          if (searchInput.value) {
            searchInput.value = '';
            applyFilter();
          } else {
            searchInput.blur();
          }
        }
      });
    }

    if (clearBtn && searchInput) {
      clearBtn.addEventListener('click', function () {
        searchInput.value = '';
        searchInput.focus();
        applyFilter();
      });
    }

    document.addEventListener('keydown', function (e) {
      if (
        e.key === '/' &&
        searchInput &&
        document.activeElement !== searchInput &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey
      ) {
        var tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
        if (tag !== 'input' && tag !== 'textarea' && tag !== 'select') {
          e.preventDefault();
          searchInput.focus();
        }
      }
    });

    applyFilter();
  }

  function init() {
    initThemeToggle();
    formatScholarMetrics();
    initPublicationFilter();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
