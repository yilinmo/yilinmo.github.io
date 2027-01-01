(function () {
  'use strict';

  var ENVS = [
    { name: 'theorem', label: 'Theorem' },
    { name: 'lemma', label: 'Lemma' },
    { name: 'remark', label: 'Remark' },
    { name: 'proposition', label: 'Proposition' },
    { name: 'definition', label: 'Definition' }
  ];

  function escapeSelector(id) {
    if (window.CSS && typeof window.CSS.escape === 'function') {
      return window.CSS.escape(id);
    }
    return id.replace(/([^\w-])/g, '\\$1');
  }

  function processTheorems() {
    ENVS.forEach(function (env) {
      var selector = 'div.' + env.name + ', div.' + env.name.toUpperCase();
      var nodes = document.querySelectorAll(selector);
      nodes.forEach(function (el, idx) {
        if (el.getAttribute('data-thm-processed') === 'true') {
          return;
        }
        el.setAttribute('data-thm-processed', 'true');
        var num = idx + 1;
        var title = document.createElement('p');
        title.className = 'thm-title';
        var strong = document.createElement('strong');
        strong.textContent = env.label + ' ' + num + '.';
        title.appendChild(strong);
        el.insertBefore(title, el.firstChild);

        var id = el.getAttribute('id');
        if (id && id.trim().length > 0) {
          var safe = escapeSelector(id.trim());
          var refs = document.querySelectorAll('a[href="#' + safe + '"], a[href$="#' + safe + '"]');
          refs.forEach(function (a) {
            a.textContent = String(num);
          });
        }
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', processTheorems);
  } else {
    processTheorems();
  }
})();
