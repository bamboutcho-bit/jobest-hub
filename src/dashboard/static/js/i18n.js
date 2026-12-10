/* JoBestHub interface translation (English -> French).
 *
 * The pages are written in English. When French is chosen, this script swaps every piece of interface
 * text for its translation from /static/i18n/fr.json: text already on the page, text the app adds later
 * (lists, toasts, error messages), placeholders, tooltips and alert/confirm dialogs.
 *
 * Matching is on whole texts, ignoring leading emoji/symbols and trailing ":" "…" etc., which are kept.
 * People's own content is never touched: form fields, anything inside [data-no-i18n] or contenteditable.
 * The choice is stored in localStorage; the first visit follows the browser language.
 */
(function () {
  'use strict';
  var KEY = 'jobesthub_lang';
  var VERSION = '6';

  function pickLang() {
    try {
      var saved = localStorage.getItem(KEY);
      if (saved === 'fr' || saved === 'en') return saved;
    } catch (e) { /* private mode */ }
    return ((navigator.language || '') + '').toLowerCase().indexOf('fr') === 0 ? 'fr' : 'en';
  }

  var lang = pickLang();
  var dict = null;        // English core text -> French
  var patterns = [];      // [{re: RegExp, fr: 'text with $1'}] for messages that contain numbers or names
  var lastOut = new WeakMap();   // text node -> what we last wrote (to tell our writes from the app's)
  var attrOrig = new WeakMap();  // element -> {attr: original English}
  var ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, CODE: 1, PRE: 1, NOSCRIPT: 1 };
  // Leading emoji/symbols and trailing punctuation are kept as they are; only the words in between are looked up.
  // A leading step number ("2. ") is kept too.
  var CORE_RE = /^((?:\d+\.\s+)?[^A-Za-z0-9À-ÿ"'(]*)([\s\S]*?)([\s:.!…?✓✔→↗›»\-–—()]*)$/;

  window.jobesthubLang = lang;
  document.documentElement.setAttribute('lang', lang);

  function lookup(core) {
    if (!core) return null;
    core = core.replace(/\s+/g, ' ');
    if (Object.prototype.hasOwnProperty.call(dict, core)) return dict[core];
    for (var i = 0; i < patterns.length; i++) {
      var p = patterns[i];
      if (p.re.test(core)) {
        return core.replace(p.re, function () {
          var groups = arguments;
          return p.fr.replace(/\$(\d)/g, function (_, n) {
            var g = groups[+n] || '';
            // translate list items inside a captured group ("Missing: Upload your CV, Your key skills")
            return g.split(/,\s*/).map(function (part) { return translate(part) || part; }).join(', ');
          });
        });
      }
    }
    return null;
  }

  function translate(text) {
    if (!text || !/[A-Za-z]{2}/.test(text)) return null;
    var trimmed = text.trim();
    var direct = lookup(trimmed);
    if (direct != null) return text.replace(trimmed, direct);
    var m = CORE_RE.exec(trimmed);
    if (!m || !m[2]) return null;
    var fr = lookup(m[2].trim());
    if (fr == null) return null;
    return text.replace(trimmed, m[1] + fr + m[3]);
  }
  window.jobesthubTranslate = function (text) { return (dict && lang === 'fr' && translate(String(text))) || text; };

  function skipped(el) {
    for (var e = el; e && e.nodeType === 1; e = e.parentElement) {
      if (SKIP[e.tagName] || e.hasAttribute('data-no-i18n') || e.isContentEditable) return true;
    }
    return false;
  }

  function doText(node) {
    var value = node.nodeValue;
    if (!value || value === lastOut.get(node)) return;
    if (!node.parentElement || skipped(node.parentElement)) return;
    var out = translate(value);
    if (out != null && out !== value) {
      lastOut.set(node, out);
      node.nodeValue = out;
    }
  }

  function doAttrs(el) {
    // A text box's own hint (placeholder/title) is interface text even though its content is not.
    if (el.tagName === 'TEXTAREA' ? (el.parentElement && skipped(el.parentElement)) || el.hasAttribute('data-no-i18n') : skipped(el)) return;
    var orig = attrOrig.get(el) || {};
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i];
      var v = el.getAttribute(a);
      if (!v || v === orig['_out_' + a]) continue;
      var out = translate(v);
      if (out != null && out !== v) {
        orig[a] = v;
        orig['_out_' + a] = out;
        el.setAttribute(a, out);
      }
    }
    if (el.tagName === 'INPUT' && /^(button|submit)$/i.test(el.type) && el.value) {
      var tv = translate(el.value);
      if (tv != null) el.value = tv;
    }
    attrOrig.set(el, orig);
  }

  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) { doAttrs(root); if (skipped(root)) return; }
    var tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (n.nodeType === 1 && (SKIP[n.tagName] || n.hasAttribute('data-no-i18n') || n.isContentEditable)) {
          if (n.tagName === 'TEXTAREA') doAttrs(n);
          return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var n;
    while ((n = tw.nextNode())) {
      if (n.nodeType === 3) doText(n); else doAttrs(n);
    }
  }

  function start() {
    walk(document.body);
    if (document.title) {
      var t = translate(document.title);
      if (t) document.title = t;
    }
    new MutationObserver(function (muts) {
      for (var i = 0; i < muts.length; i++) {
        var m = muts[i];
        if (m.type === 'characterData') doText(m.target);
        else if (m.type === 'attributes') doAttrs(m.target);
        else for (var j = 0; j < m.addedNodes.length; j++) walk(m.addedNodes[j]);
      }
    }).observe(document.body, {
      childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS
    });
    // Browser dialogs the app opens
    ['alert', 'confirm', 'prompt'].forEach(function (fn) {
      var orig = window[fn];
      if (typeof orig !== 'function') return;
      window[fn] = function (msg) {
        var args = Array.prototype.slice.call(arguments);
        args[0] = window.jobesthubTranslate(msg);
        return orig.apply(window, args);
      };
    });
  }

  // ---- Language switch (any element with [data-lang-switch]) ----
  window.setJobesthubLang = function (next) {
    try { localStorage.setItem(KEY, next); } catch (e) { /* ignore */ }
    location.reload();
  };
  function paintSwitches() {
    var els = document.querySelectorAll('[data-lang-switch]');
    for (var i = 0; i < els.length; i++) {
      els[i].setAttribute('data-no-i18n', '');
      els[i].textContent = lang === 'fr' ? 'EN' : 'FR';
      els[i].title = lang === 'fr' ? 'Switch to English' : 'Passer en français';
      els[i].onclick = function (e) { e.preventDefault(); window.setJobesthubLang(lang === 'fr' ? 'en' : 'fr'); };
    }
  }

  function ready(fn) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
    else fn();
  }

  window.jobesthubPaintSwitches = paintSwitches;
  ready(paintSwitches);
  if (lang !== 'fr') return;

  // Hide the page until it's translated, so English doesn't flash first (max 1.5 s)
  var veil = document.createElement('style');
  veil.textContent = 'body{visibility:hidden}';
  document.head.appendChild(veil);
  var unveil = function () { if (veil.parentNode) veil.parentNode.removeChild(veil); };
  setTimeout(unveil, 1500);

  fetch('/static/i18n/fr.json?v=' + VERSION, { cache: 'force-cache' })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      dict = data.strings || {};
      patterns = (data.patterns || []).map(function (p) { return { re: new RegExp(p.re), fr: p.fr }; });
      ready(function () { start(); paintSwitches(); unveil(); });
    })
    .catch(function () { unveil(); });
})();
