/* ============================================================
   json-viewer-v2.js — XLibrary Result v2
   Standalone interactive JSON tree viewer.
   Exposes: rJV(containerId, data, title, expanded)
   ============================================================ */

(function (global) {
  'use strict';

  /**
   * Initialise a JSON viewer inside the element with the given ID.
   *
   * @param {string}  cid   — ID of the container div (must already exist in DOM)
   * @param {*}       data  — Any JSON-serialisable value
   * @param {string}  title — Label shown in the viewer header
   * @param {boolean} exp   — Whether to expand the root level by default
   */
  function rJV(cid, data, title, exp) {
    var c = document.getElementById(cid);
    if (!c) return;

    var json = JSON.stringify(data, null, 2);

    /* ---- Header ---- */
    var hd = document.createElement('div'); hd.className = 'jv-hd';
    var tt = document.createElement('span'); tt.className = 'jv-t'; tt.textContent = title || '';
    var acts = document.createElement('div'); acts.className = 'jv-acts';

    var bExp = document.createElement('button'); bExp.className = 'jv-b'; bExp.textContent = 'Expand All';
    bExp.addEventListener('click', function () {
      c.querySelectorAll('.jv-col').forEach(function (n) { n.classList.remove('jv-col'); });
    });

    var bCol = document.createElement('button'); bCol.className = 'jv-b'; bCol.textContent = 'Collapse All';
    bCol.addEventListener('click', function () {
      c.querySelectorAll('.jv-nd').forEach(function (n) { n.classList.add('jv-col'); });
    });

    var bCp = document.createElement('button'); bCp.className = 'jv-b'; bCp.textContent = 'Copy';
    bCp.addEventListener('click', function () {
      navigator.clipboard.writeText(json).then(function () {
        if (typeof global.showToast === 'function') global.showToast('Copied to clipboard');
      });
    });

    acts.appendChild(bExp); acts.appendChild(bCol); acts.appendChild(bCp);
    hd.appendChild(tt); hd.appendChild(acts);
    c.appendChild(hd);

    /* ---- Content area ---- */
    var ct = document.createElement('div'); ct.className = 'jv-ct';
    var ln = 0;

    function mkLn() {
      ln++;
      var s = document.createElement('span'); s.className = 'jv-ln'; s.textContent = ln; return s;
    }

    function mkInd(d) {
      var spans = [];
      for (var i = 0; i < d; i++) {
        var s = document.createElement('span'); s.className = 'jv-ind'; s.dataset.d = i % 5; spans.push(s);
      }
      return spans;
    }

    function renderVal(parent, key, val, depth, isLast) {
      var isObj = val !== null && typeof val === 'object' && !Array.isArray(val);
      var isArr = Array.isArray(val);
      var comma = isLast ? '' : ',';

      if (!isObj && !isArr) {
        var row = document.createElement('div'); row.className = 'jv-r';
        row.appendChild(mkLn());
        mkInd(depth).forEach(function (s) { row.appendChild(s); });
        var sp = document.createElement('span'); sp.style.width = '20px'; sp.style.display = 'inline-block'; row.appendChild(sp);
        if (key !== null) {
          var k = document.createElement('span'); k.className = 'jv-k'; k.textContent = '"' + key + '"'; row.appendChild(k);
          var co = document.createElement('span'); co.className = 'jv-co'; co.textContent = ':'; row.appendChild(co);
        }
        var v = document.createElement('span');
        if (val === null)             { v.className = 'jv-null'; v.textContent = 'null'; }
        else if (typeof val === 'boolean') { v.className = 'jv-bool'; v.textContent = String(val); }
        else if (typeof val === 'number')  { v.className = 'jv-n'; v.textContent = String(val); }
        else {
          v.className = 'jv-s';
          var sv = String(val);
          v.textContent = '"' + (sv.length > 80 ? sv.substring(0, 77) + '...' : sv) + '"';
        }
        row.appendChild(v);
        if (comma) { var cm = document.createElement('span'); cm.className = 'jv-cm'; cm.textContent = comma; row.appendChild(cm); }
        parent.appendChild(row);
        return;
      }

      var keys = isArr ? val : Object.keys(val);
      var len  = isArr ? val.length : keys.length;
      var ob = isArr ? '[' : '{';
      var cb = isArr ? ']' : '}';

      var nd = document.createElement('div'); nd.className = 'jv-nd';
      if (!exp && depth > 0) nd.classList.add('jv-col');

      var openRow = document.createElement('div'); openRow.className = 'jv-r';
      openRow.style.cursor = 'pointer'; openRow.style.userSelect = 'none';
      openRow.addEventListener('click', function (e) { e.stopPropagation(); nd.classList.toggle('jv-col'); });
      openRow.appendChild(mkLn());
      mkInd(depth).forEach(function (s) { openRow.appendChild(s); });

      var arrow = document.createElement('span');
      arrow.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;color:#52525b;transition:transform 0.15s;margin-right:4px;flex-shrink:0';
      arrow.textContent = '\u25BC'; arrow.style.fontSize = '8px';
      openRow.appendChild(arrow);

      if (key !== null) {
        var k2 = document.createElement('span'); k2.className = 'jv-k'; k2.textContent = '"' + key + '"'; openRow.appendChild(k2);
        var co2 = document.createElement('span'); co2.className = 'jv-co'; co2.textContent = ':'; openRow.appendChild(co2);
      }

      var br = document.createElement('span'); br.className = 'jv-br'; br.textContent = ob; openRow.appendChild(br);
      var ell = document.createElement('span');
      ell.style.cssText = 'color:#52525b;display:none';
      ell.textContent = ' ... ' + len + (isArr ? ' items' : ' keys') + ' ' + cb + comma;
      openRow.appendChild(ell);
      nd.appendChild(openRow);

      var children = document.createElement('div'); children.className = 'jv-ch';
      for (var i = 0; i < len; i++) {
        var ck = isArr ? null : keys[i];
        var cv = isArr ? val[i] : val[keys[i]];
        renderVal(children, ck, cv, depth + 1, i === len - 1);
      }
      nd.appendChild(children);

      var closeRow = document.createElement('div'); closeRow.className = 'jv-r';
      closeRow.appendChild(mkLn());
      mkInd(depth).forEach(function (s) { closeRow.appendChild(s); });
      var sp2 = document.createElement('span'); sp2.style.width = '20px'; sp2.style.display = 'inline-block'; closeRow.appendChild(sp2);
      var cbr = document.createElement('span'); cbr.className = 'jv-br'; cbr.textContent = cb; closeRow.appendChild(cbr);
      if (comma) { var cm2 = document.createElement('span'); cm2.className = 'jv-cm'; cm2.textContent = comma; closeRow.appendChild(cm2); }
      nd.appendChild(closeRow);
      parent.appendChild(nd);
    }

    renderVal(ct, null, data, 0, true);
    c.appendChild(ct);

    /* Collapsed state CSS — injected once into <head> */
    if (!document.getElementById('jv-style')) {
      var style = document.createElement('style');
      style.id = 'jv-style';
      style.textContent =
        '.jv-col>.jv-ch,.jv-col>.jv-r:last-child{display:none}' +
        '.jv-col>.jv-r:first-child span[style*="display:none"]{display:inline!important}' +
        '.jv-col>.jv-r:first-child span[style*="8px"]{transform:rotate(-90deg)}';
      document.head.appendChild(style);
    }
  }

  /* Expose globally */
  global.rJV = rJV;

}(window));
