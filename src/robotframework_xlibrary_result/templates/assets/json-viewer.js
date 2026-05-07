/* ============================================================
   JSON Viewer — Pure Vanilla JS
   Standalone interactive JSON tree viewer for HTML reports.
   No frameworks, no npm, no imports.
   ============================================================ */

(function () {
  'use strict';

  // ----------------------------------------------------------
  //  Constants
  // ----------------------------------------------------------
  var URL_REGEX = /^https?:\/\//;
  var LONG_STRING_LIMIT = 80;
  var INDENT_COLORS = 5; // number of cycling indent-guide colors
  var LAZY_THRESHOLD = 1000; // node count before lazy rendering kicks in

  // ----------------------------------------------------------
  //  Utility helpers
  // ----------------------------------------------------------

  /**
   * Shorthand for document.createElement with optional className.
   */
  function el(tag, className) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    return node;
  }

  /**
   * Safely remove all children from an element using DOM methods.
   */
  function clearChildren(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  /**
   * Count the total number of leaf + branch nodes in a value
   * (used to decide whether lazy rendering is needed).
   */
  function countNodes(value) {
    if (value === null || typeof value !== 'object') return 1;
    var total = 1;
    var keys = Array.isArray(value) ? value : Object.keys(value);
    for (var i = 0; i < keys.length; i++) {
      var child = Array.isArray(value) ? keys[i] : value[keys[i]];
      total += countNodes(child);
      if (total > LAZY_THRESHOLD) return total; // early exit
    }
    return total;
  }

  // ----------------------------------------------------------
  //  JsonViewer Class
  // ----------------------------------------------------------

  /**
   * @param {HTMLElement} container - A div with [data-json-viewer]
   */
  function JsonViewer(container) {
    this.container = container;

    // -- Read configuration attributes --
    this.title = container.getAttribute('data-title') || '';
    this.lineNumbers = container.getAttribute('data-line-numbers') !== 'false';
    this.indentGuides = container.getAttribute('data-indent-guides') !== 'false';
    this.truncation = parseInt(container.getAttribute('data-truncation'), 10) || 5;

    // Expansion: "true" | "false" | number (depth)
    var rawExpanded = container.getAttribute('data-expanded');
    if (rawExpanded === 'true') {
      this.defaultExpand = Infinity;
    } else if (rawExpanded && !isNaN(parseInt(rawExpanded, 10)) && rawExpanded !== 'false') {
      this.defaultExpand = parseInt(rawExpanded, 10);
    } else {
      this.defaultExpand = 0; // root only
    }

    // -- Parse JSON from <script type="application/json"> --
    this.rawJSON = '';
    this.data = null;
    this.parseError = null;

    var script = container.querySelector('script[type="application/json"]');
    if (script) {
      this.rawJSON = script.textContent || '';
      try {
        this.data = JSON.parse(this.rawJSON);
      } catch (e) {
        this.parseError = e.message;
      }
    }

    // -- Track total nodes for lazy rendering --
    this.totalNodes = this.data !== null ? countNodes(this.data) : 0;
    this.useLazy = this.totalNodes > LAZY_THRESHOLD;

    // -- Row counter (for line numbers) --
    this._lineCounter = 0;

    // -- Keep references to all fold-able nodes --
    this._foldNodes = [];

    // -- Build the viewer --
    this.render();
  }

  // ----------------------------------------------------------
  //  render() — Build the complete viewer DOM
  // ----------------------------------------------------------
  JsonViewer.prototype.render = function () {
    var self = this;

    // Preserve <script> tags, clear everything else
    var scripts = [];
    var scriptEls = this.container.querySelectorAll('script[type="application/json"]');
    for (var s = 0; s < scriptEls.length; s++) {
      scripts.push(scriptEls[s]);
    }
    clearChildren(this.container);
    // Re-attach scripts (hidden) so the raw data stays in the DOM
    for (var s = 0; s < scripts.length; s++) {
      this.container.appendChild(scripts[s]);
    }

    // Use the container itself (which already has jv-container class from Python)
    // instead of creating an inner wrapper to avoid double-nesting.
    var wrapper = this.container;

    // -- Header --
    var header = el('div', 'jv-header');

    var titleSpan = el('span', 'jv-title');
    titleSpan.textContent = this.title;
    header.appendChild(titleSpan);

    var actions = el('div', 'jv-actions');

    var btnExpand = el('button', 'jv-btn');
    btnExpand.textContent = 'Expand All';
    btnExpand.addEventListener('click', function () { self.expandAll(); });

    var btnCollapse = el('button', 'jv-btn');
    btnCollapse.textContent = 'Collapse All';
    btnCollapse.addEventListener('click', function () { self.collapseAll(); });

    var btnCopy = el('button', 'jv-btn');
    btnCopy.textContent = 'Copy';
    btnCopy.addEventListener('click', function () { self.copyToClipboard(btnCopy); });

    actions.appendChild(btnExpand);
    actions.appendChild(btnCollapse);
    actions.appendChild(btnCopy);
    header.appendChild(actions);
    wrapper.appendChild(header);

    // -- Content --
    var content = el('div', 'jv-content');
    this._contentEl = content;

    if (this.parseError) {
      // JSON parse failed — show error + raw text
      var errRow = el('div', 'jv-row');
      var errMsg = el('span', 'jv-null');
      errMsg.textContent = 'JSON Parse Error: ' + this.parseError;
      errRow.appendChild(errMsg);
      content.appendChild(errRow);

      var pre = document.createElement('pre');
      pre.style.cssText = 'color:#9ca3af;padding:8px 12px;margin:0;white-space:pre-wrap;word-break:break-all;';
      pre.textContent = this.rawJSON;
      content.appendChild(pre);
    } else if (this.data === null && !this.rawJSON) {
      // No <script> tag at all
      var emptyRow = el('div', 'jv-row');
      var emptyMsg = el('span', 'jv-null');
      emptyMsg.textContent = '(Empty)';
      emptyRow.appendChild(emptyMsg);
      content.appendChild(emptyRow);
    } else {
      // Normal rendering
      this._lineCounter = 0;
      this._foldNodes = [];
      this.renderNode(content, null, this.data, 0, true);
    }

    wrapper.appendChild(content);

    // Recalculate line numbers once after initial render
    this.updateLineNumbers();
  };

  // ----------------------------------------------------------
  //  renderNode() — Recursively render a JSON node
  // ----------------------------------------------------------

  /**
   * @param {HTMLElement} parent   - DOM parent to append rows to
   * @param {string|null} key     - property key (null for root / array items)
   * @param {*}           value   - the JSON value
   * @param {number}      depth   - current nesting depth
   * @param {boolean}     isLast  - is this the last sibling?
   */
  JsonViewer.prototype.renderNode = function (parent, key, value, depth, isLast) {
    var self = this;
    var isObject = value !== null && typeof value === 'object' && !Array.isArray(value);
    var isArray = Array.isArray(value);

    if (isObject || isArray) {
      // ----- Object / Array node -----
      var node = el('div', 'jv-node');
      var shouldExpand = depth < this.defaultExpand;

      if (!shouldExpand) {
        node.classList.add('jv-collapsed');
      }

      this._foldNodes.push(node);

      // -- Opening row: arrow + key + bracket --
      var openRow = el('div', 'jv-row');
      this._appendLineNum(openRow);
      this._appendIndents(openRow, depth);

      var arrow = el('span', 'jv-fold-arrow');
      openRow.appendChild(arrow);

      // Click anywhere on the opening row to toggle fold
      openRow.classList.add('jv-row-foldable');
      openRow.addEventListener('click', function (e) {
        // Don't toggle if user clicked a link, button, or "Show more"
        var target = e.target;
        if (target.tagName === 'A' || target.tagName === 'BUTTON' ||
            target.classList.contains('jv-show-more-text') ||
            target.classList.contains('jv-url')) return;
        self.toggleFold(node);
      });

      if (key !== null) {
        var keySpan = el('span', 'jv-key');
        keySpan.textContent = '"' + key + '"';
        openRow.appendChild(keySpan);

        var colon = el('span', 'jv-colon');
        colon.textContent = ':';
        openRow.appendChild(colon);
      }

      var openBracket = el('span', 'jv-bracket');
      openBracket.textContent = isArray ? '[' : '{';
      openRow.appendChild(openBracket);

      // Ellipsis + summary (visible only when collapsed)
      var ellipsis = el('span', 'jv-ellipsis');
      ellipsis.textContent = '...';
      openRow.appendChild(ellipsis);

      var summary = el('span', 'jv-summary');
      var count = isArray ? value.length : Object.keys(value).length;
      summary.textContent = isArray
        ? '(' + count + ' item' + (count !== 1 ? 's' : '') + ')'
        : '(' + count + ' key' + (count !== 1 ? 's' : '') + ')';
      openRow.appendChild(summary);

      // Inline closing bracket (shown when collapsed)
      var closeBracketInline = el('span', 'jv-bracket jv-close-inline');
      closeBracketInline.textContent = isArray ? ']' : '}';
      closeBracketInline.style.display = 'none';
      openRow.appendChild(closeBracketInline);

      // Inline comma after closing bracket when collapsed and not last
      var commaInline = null;
      if (!isLast) {
        commaInline = el('span', 'jv-comma jv-comma-inline');
        commaInline.textContent = ',';
        commaInline.style.display = 'none';
        openRow.appendChild(commaInline);
      }

      node.appendChild(openRow);

      // -- Children container --
      var children = el('div', 'jv-children');

      if (isArray) {
        this._renderArrayChildren(children, value, depth + 1);
      } else {
        var objKeys = Object.keys(value);
        for (var i = 0; i < objKeys.length; i++) {
          this.renderNode(children, objKeys[i], value[objKeys[i]], depth + 1, i === objKeys.length - 1);
        }
      }

      node.appendChild(children);

      // -- Closing bracket row --
      var closeRow = el('div', 'jv-row jv-close-row');
      this._appendLineNum(closeRow);
      this._appendIndents(closeRow, depth);

      // Spacer to align with content (no arrow, but same width)
      var arrowSpacer = el('span');
      arrowSpacer.style.cssText = 'display:inline-block;width:20px;flex-shrink:0;';
      closeRow.appendChild(arrowSpacer);

      var closeBracket = el('span', 'jv-bracket');
      closeBracket.textContent = isArray ? ']' : '}';
      closeRow.appendChild(closeBracket);

      if (!isLast) {
        var comma = el('span', 'jv-comma');
        comma.textContent = ',';
        closeRow.appendChild(comma);
      }

      node.appendChild(closeRow);

      // Sync inline bracket visibility based on initial collapsed state
      this._syncCollapseDisplay(node, closeBracketInline, commaInline);

      parent.appendChild(node);
    } else {
      // ----- Primitive value -----
      var row = el('div', 'jv-row');
      this._appendLineNum(row);
      this._appendIndents(row, depth);

      // Arrow spacer for alignment
      var spacer = el('span');
      spacer.style.cssText = 'display:inline-block;width:20px;flex-shrink:0;';
      row.appendChild(spacer);

      if (key !== null) {
        var pKeySpan = el('span', 'jv-key');
        pKeySpan.textContent = '"' + key + '"';
        row.appendChild(pKeySpan);

        var pColon = el('span', 'jv-colon');
        pColon.textContent = ':';
        row.appendChild(pColon);
      }

      row.appendChild(this.renderValue(value));

      if (!isLast) {
        var pComma = el('span', 'jv-comma');
        pComma.textContent = ',';
        row.appendChild(pComma);
      }

      parent.appendChild(row);
    }
  };

  // ----------------------------------------------------------
  //  _renderArrayChildren() — Handle array truncation
  // ----------------------------------------------------------
  JsonViewer.prototype._renderArrayChildren = function (container, arr, depth) {
    var self = this;
    var limit = this.truncation;
    var total = arr.length;
    var showAll = total <= limit;

    // Render initial visible items
    var visibleCount = showAll ? total : limit;
    for (var i = 0; i < visibleCount; i++) {
      this.renderNode(container, null, arr[i], depth, showAll && i === total - 1);
    }

    if (!showAll) {
      // Hidden items wrapper
      var hiddenWrapper = el('div', 'jv-truncated');
      hiddenWrapper.style.display = 'none';
      for (var j = limit; j < total; j++) {
        this.renderNode(hiddenWrapper, null, arr[j], depth, j === total - 1);
      }
      container.appendChild(hiddenWrapper);

      // "Show more" button row
      var moreRow = el('div', 'jv-row');
      this._appendLineNum(moreRow);
      this._appendIndents(moreRow, depth);

      var moreBtn = el('button', 'jv-show-more');
      moreBtn.textContent = 'Show ' + (total - limit) + ' more items...';
      moreBtn.addEventListener('click', function () {
        hiddenWrapper.style.display = 'block';
        moreRow.style.display = 'none';
        self.updateLineNumbers();
      });
      moreRow.appendChild(moreBtn);
      container.appendChild(moreRow);
    }
  };

  // ----------------------------------------------------------
  //  renderValue() — Return a span for a primitive value
  // ----------------------------------------------------------
  JsonViewer.prototype.renderValue = function (value) {
    if (value === null) {
      var nullSpan = el('span', 'jv-null');
      nullSpan.textContent = 'null';
      return nullSpan;
    }

    switch (typeof value) {
      case 'string':
        return this._renderStringValue(value);

      case 'number':
        var numSpan = el('span', 'jv-number');
        numSpan.textContent = String(value);
        return numSpan;

      case 'boolean':
        var boolSpan = el('span', 'jv-boolean');
        boolSpan.textContent = String(value);
        return boolSpan;

      default:
        var defSpan = el('span', 'jv-string');
        defSpan.textContent = '"' + String(value) + '"';
        return defSpan;
    }
  };

  // ----------------------------------------------------------
  //  _renderStringValue() — Strings with URL detection + truncation
  // ----------------------------------------------------------
  JsonViewer.prototype._renderStringValue = function (value) {
    var isUrl = URL_REGEX.test(value);
    var isLong = value.length > LONG_STRING_LIMIT;

    if (isUrl) {
      var anchor = document.createElement('a');
      anchor.className = 'jv-url';
      anchor.href = value;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
      anchor.textContent = '"' + value + '"';
      return anchor;
    }

    if (isLong) {
      var container = el('span');

      var truncSpan = el('span', 'jv-string jv-string-long');
      truncSpan.textContent = '"' + value.substring(0, LONG_STRING_LIMIT) + '..."';
      container.appendChild(truncSpan);

      var fullSpan = el('span', 'jv-string');
      fullSpan.textContent = '"' + value + '"';
      fullSpan.style.display = 'none';
      container.appendChild(fullSpan);

      var moreBtn = el('button', 'jv-show-more-text');
      moreBtn.textContent = 'Show more';
      moreBtn.addEventListener('click', function () {
        var showing = truncSpan.style.display !== 'none';
        if (showing) {
          truncSpan.style.display = 'none';
          fullSpan.style.display = 'inline';
          moreBtn.textContent = 'Show less';
        } else {
          truncSpan.style.display = 'inline-block';
          fullSpan.style.display = 'none';
          moreBtn.textContent = 'Show more';
        }
      });
      container.appendChild(moreBtn);

      return container;
    }

    var strSpan = el('span', 'jv-string');
    strSpan.textContent = '"' + value + '"';
    return strSpan;
  };

  // ----------------------------------------------------------
  //  Indent guides helper
  // ----------------------------------------------------------
  JsonViewer.prototype._appendIndents = function (row, depth) {
    if (!this.indentGuides) {
      // No guides — just use padding
      if (depth > 0) {
        var spacer = el('span');
        spacer.style.paddingLeft = (depth * 20) + 'px';
        row.appendChild(spacer);
      }
      return;
    }

    for (var i = 0; i < depth; i++) {
      var guide = el('span', 'jv-indent');
      guide.setAttribute('data-depth', String(i % INDENT_COLORS));
      row.appendChild(guide);
    }
  };

  // ----------------------------------------------------------
  //  Line number helper
  // ----------------------------------------------------------
  JsonViewer.prototype._appendLineNum = function (row) {
    if (!this.lineNumbers) return;

    var ln = el('span', 'jv-line-num');
    ln.textContent = '';
    row.appendChild(ln);
  };

  // ----------------------------------------------------------
  //  toggleFold() — Toggle collapsed state on a node
  // ----------------------------------------------------------
  JsonViewer.prototype.toggleFold = function (nodeEl) {
    var isCollapsed = nodeEl.classList.toggle('jv-collapsed');

    // Sync inline bracket display
    var openRow = nodeEl.querySelector(':scope > .jv-row');
    var inlineBracket = openRow ? openRow.querySelector('.jv-close-inline') : null;
    var inlineComma = openRow ? openRow.querySelector('.jv-comma-inline') : null;
    var closeRow = nodeEl.querySelector(':scope > .jv-close-row');

    if (inlineBracket) {
      inlineBracket.style.display = isCollapsed ? 'inline' : 'none';
    }
    if (inlineComma) {
      inlineComma.style.display = isCollapsed ? 'inline' : 'none';
    }
    if (closeRow) {
      closeRow.style.display = isCollapsed ? 'none' : '';
    }

    this.updateLineNumbers();
  };

  // ----------------------------------------------------------
  //  _syncCollapseDisplay() — Set initial inline bracket visibility
  // ----------------------------------------------------------
  JsonViewer.prototype._syncCollapseDisplay = function (node, inlineBracket, inlineComma) {
    var isCollapsed = node.classList.contains('jv-collapsed');
    var closeRow = node.querySelector(':scope > .jv-close-row');

    if (inlineBracket) {
      inlineBracket.style.display = isCollapsed ? 'inline' : 'none';
    }
    if (inlineComma) {
      inlineComma.style.display = isCollapsed ? 'inline' : 'none';
    }
    if (closeRow) {
      closeRow.style.display = isCollapsed ? 'none' : '';
    }
  };

  // ----------------------------------------------------------
  //  expandAll()
  // ----------------------------------------------------------
  JsonViewer.prototype.expandAll = function () {
    for (var i = 0; i < this._foldNodes.length; i++) {
      var node = this._foldNodes[i];
      node.classList.remove('jv-collapsed');

      var openRow = node.querySelector(':scope > .jv-row');
      var inlineBracket = openRow ? openRow.querySelector('.jv-close-inline') : null;
      var inlineComma = openRow ? openRow.querySelector('.jv-comma-inline') : null;
      var closeRow = node.querySelector(':scope > .jv-close-row');

      if (inlineBracket) inlineBracket.style.display = 'none';
      if (inlineComma) inlineComma.style.display = 'none';
      if (closeRow) closeRow.style.display = '';
    }
    this.updateLineNumbers();
  };

  // ----------------------------------------------------------
  //  collapseAll()
  // ----------------------------------------------------------
  JsonViewer.prototype.collapseAll = function () {
    for (var i = 0; i < this._foldNodes.length; i++) {
      var node = this._foldNodes[i];
      node.classList.add('jv-collapsed');

      var openRow = node.querySelector(':scope > .jv-row');
      var inlineBracket = openRow ? openRow.querySelector('.jv-close-inline') : null;
      var inlineComma = openRow ? openRow.querySelector('.jv-comma-inline') : null;
      var closeRow = node.querySelector(':scope > .jv-close-row');

      if (inlineBracket) inlineBracket.style.display = 'inline';
      if (inlineComma) inlineComma.style.display = 'inline';
      if (closeRow) closeRow.style.display = 'none';
    }

    // Keep root expanded so the viewer is not completely blank
    if (this._foldNodes.length > 0) {
      var root = this._foldNodes[0];
      root.classList.remove('jv-collapsed');

      var rootOpenRow = root.querySelector(':scope > .jv-row');
      var rootInlineBracket = rootOpenRow ? rootOpenRow.querySelector('.jv-close-inline') : null;
      var rootInlineComma = rootOpenRow ? rootOpenRow.querySelector('.jv-comma-inline') : null;
      var rootCloseRow = root.querySelector(':scope > .jv-close-row');

      if (rootInlineBracket) rootInlineBracket.style.display = 'none';
      if (rootInlineComma) rootInlineComma.style.display = 'none';
      if (rootCloseRow) rootCloseRow.style.display = '';
    }

    this.updateLineNumbers();
  };

  // ----------------------------------------------------------
  //  copyToClipboard()
  // ----------------------------------------------------------
  JsonViewer.prototype.copyToClipboard = function (btnEl) {
    var text;
    try {
      text = JSON.stringify(this.data, null, 2);
    } catch (e) {
      text = this.rawJSON;
    }

    var showFeedback = function () {
      if (!btnEl) return;
      var orig = btnEl.textContent;
      btnEl.textContent = 'Copied!';
      btnEl.classList.add('active');
      setTimeout(function () {
        btnEl.textContent = orig;
        btnEl.classList.remove('active');
      }, 1500);
    };

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(showFeedback);
    } else {
      // Fallback for older browsers / non-HTTPS contexts
      var textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.style.cssText = 'position:fixed;left:-9999px;';
      document.body.appendChild(textarea);
      textarea.select();
      try { document.execCommand('copy'); } catch (ignore) { /* noop */ }
      document.body.removeChild(textarea);
      showFeedback();
    }
  };

  // ----------------------------------------------------------
  //  updateLineNumbers() — Recalculate visible line numbers
  // ----------------------------------------------------------
  JsonViewer.prototype.updateLineNumbers = function () {
    if (!this.lineNumbers || !this._contentEl) return;

    var rows = this._contentEl.querySelectorAll('.jv-row');
    var lineNum = 1;

    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      var ln = row.querySelector('.jv-line-num');
      if (!ln) continue;

      // Skip rows that are hidden (inside collapsed children or truncated)
      if (!this._isRowVisible(row)) {
        ln.textContent = '';
        continue;
      }

      ln.textContent = String(lineNum);
      lineNum++;
    }
  };

  // ----------------------------------------------------------
  //  _isRowVisible() — Check if a row is currently visible
  // ----------------------------------------------------------
  JsonViewer.prototype._isRowVisible = function (row) {
    // A row is hidden if:
    //  1. Its own display is 'none'
    //  2. Any ancestor .jv-children has a collapsed .jv-node parent
    //  3. It is inside a hidden .jv-truncated wrapper
    if (row.style.display === 'none') return false;

    var parent = row.parentElement;
    while (parent && parent !== this._contentEl) {
      // Check truncated wrapper visibility
      if (parent.classList.contains('jv-truncated') && parent.style.display === 'none') {
        return false;
      }
      // Check collapsed children
      if (parent.classList.contains('jv-children')) {
        var nodeParent = parent.parentElement;
        if (nodeParent && nodeParent.classList.contains('jv-collapsed')) {
          return false;
        }
      }
      parent = parent.parentElement;
    }
    return true;
  };

  // ----------------------------------------------------------
  //  Auto-initialization on DOMContentLoaded
  // ----------------------------------------------------------

  function initViewers(root) {
    var containers = (root || document).querySelectorAll('[data-json-viewer]:not([data-jv-init])');
    for (var i = 0; i < containers.length; i++) {
      containers[i].setAttribute('data-jv-init', '1');
      new JsonViewer(containers[i]);
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    initViewers(document);
  });

  // Also observe for dynamically added viewers (e.g. step card expansion
  // injects HTML via innerHTML which may contain viewer markup).
  if (typeof MutationObserver !== 'undefined') {
    var observer = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i++) {
        var added = mutations[i].addedNodes;
        for (var j = 0; j < added.length; j++) {
          var node = added[j];
          if (node.nodeType !== 1) continue;
          if (node.hasAttribute && node.hasAttribute('data-json-viewer') && !node.hasAttribute('data-jv-init')) {
            node.setAttribute('data-jv-init', '1');
            new JsonViewer(node);
          }
          var nested = node.querySelectorAll ? node.querySelectorAll('[data-json-viewer]:not([data-jv-init])') : [];
          for (var k = 0; k < nested.length; k++) {
            nested[k].setAttribute('data-jv-init', '1');
            new JsonViewer(nested[k]);
          }
        }
      }
    });
    if (document.body) {
      observer.observe(document.body, { childList: true, subtree: true });
    } else {
      document.addEventListener('DOMContentLoaded', function () {
        observer.observe(document.body, { childList: true, subtree: true });
      });
    }
  }

  // Expose globally so callers can create viewers programmatically
  window.JsonViewer = JsonViewer;

})();
