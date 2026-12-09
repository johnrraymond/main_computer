/* MCEL mouse buffer: independent, document-local information acquisition.
 * Native selection is temporary; the committed text is an immutable snapshot.
 * Only promoted host roots opt in. No application-specific rules or storage.
 */
(function (global) {
  'use strict';
  if (global.McelMouseBuffer) return;
  const NAME = 'mcel-mouse-buffer';
  const ATTR = 'data-mcel-mouse-buffer';
  const DRAGGING = 'data-mcel-mouse-buffer-dragging';
  const CHROME = 'data-mcel-semantic-chrome';
  const instances = new WeakMap();
  const EDITORS = [
    'input', 'textarea', 'select', 'option', '[contenteditable]:not([contenteditable="false"])',
    '.xterm', '.monaco-editor', '.cm-editor', '.CodeMirror', '.mcel-terminal-viewport',
    '.document-canvas', '[data-mcel-chrome-exclusion]', '[role="textbox"]',
    'iframe', 'canvas', '[data-mcel-mouse-buffer-exclude]'
  ].join(',');
  const CONTROLS = [EDITORS, 'button', 'a', 'label', 'summary', '[role="button"]',
    '[role="tab"]', '[role="switch"]', '[role="slider"]', '[role="separator"]',
    '[role="checkbox"]', '[role="radio"]', '[draggable="true"]'].join(',');
  const eligibleCSS = `:not(:is(${CONTROLS})):not(:is(${CONTROLS}) *)`;
  const scoped = `[${ATTR}]`;
  const acquiring = `[${ATTR}="acquiring"]`;
  const CSS_TEXT = `
    ${scoped}, ${scoped} *${eligibleCSS} {
      user-select: text !important; -webkit-user-select: text !important;
    }
    ${acquiring}::selection, ${acquiring} *${eligibleCSS}::selection {
      background-color: transparent !important; color: inherit !important; text-shadow: none !important;
    }
    ${scoped}, ${scoped} * { --mcel-mouse-buffer-ink: #e8bc58; }
    ${scoped}[${CHROME}="chrome-vulcan"], ${scoped}[${CHROME}="chrome-vulcan"] *,
    [${CHROME}="chrome-vulcan"] ${scoped}, [${CHROME}="chrome-vulcan"] ${scoped} * {
      --mcel-mouse-buffer-ink: #397fdf;
    }
    ::highlight(${NAME}) {
      background-color: transparent; text-decoration-line: underline;
      text-decoration-style: solid; text-decoration-color: var(--mcel-mouse-buffer-ink, #e8bc58);
      text-decoration-thickness: 1px; text-shadow: none;
    }`;
  function install(root, appId) {
    if (!root?.isConnected) return null;
    const doc = root.ownerDocument, win = doc.defaultView;
    if (!win?.Highlight || !win.CSS?.highlights) return null;
    const previous = instances.get(doc);
    if (previous?.root === root) return previous.api;
    previous?.api.destroy();
    const abort = new win.AbortController();
    const opts = {capture: true, signal: abort.signal};
    const highlight = new win.Highlight();
    const style = doc.createElement('style');
    style.dataset.mcelMouseBufferStyle = '';
    style.textContent = CSS_TEXT;
    doc.head.append(style);
    win.CSS.highlights.set(NAME, highlight);
    root.removeAttribute(DRAGGING);
    root.setAttribute(ATTR, 'ready');
    let buffer = null, source = null, range = null, gesture = null, frame = 0, suppress = false;
    let destroyed = false;
    const element = n => n?.nodeType === 1 ? n : n?.parentElement;
    const eligible = n => {
      const el = element(n);
      return !!(el && root.contains(el) && !el.closest(CONTROLS));
    };
    function identity(n) {
      const el = element(n);
      return JSON.stringify(['data-record-key', 'data-record-field', 'data-mcel-selection-key',
        'data-mcel-selection-scope', 'data-mcel-region'].map(key =>
        el?.closest(`[${key}]`)?.getAttribute(key) ?? null));
    }
    function acquire() {
      const s = doc.getSelection();
      if (!s || s.isCollapsed || !s.rangeCount || !eligible(s.anchorNode) || !eligible(s.focusNode)) return null;
      const r = s.getRangeAt(0).cloneRange();
      // Do not acquire across native editors or embedded surfaces, even if the
      // start and end are ordinary text. Inspect only the range's common subtree.
      const common = element(r.commonAncestorContainer);
      for (const el of common?.querySelectorAll(EDITORS) || []) {
        if (r.intersectsNode(el)) return null;
      }
      return {range: r, text: String(s)};
    }
    function render(r) {
      highlight.clear();
      if (r && !r.collapsed && r.startContainer.isConnected && r.endContainer.isConnected) highlight.add(r);
    }
    const observer = new win.MutationObserver(validate);
    function invalidateVisual() {
      observer.disconnect();
      range = null;
      source = null;
      highlight.clear();
    }
    function clear() { buffer = null; invalidateVisual(); }
    function validate() {
      if (!range || !source || gesture) return;
      if (!root.contains(source.start) || !root.contains(source.end) ||
          range.startContainer !== source.start || range.endContainer !== source.end ||
          range.startOffset !== source.startOffset || range.endOffset !== source.endOffset ||
          identity(range.startContainer) !== source.startIdentity ||
          identity(range.endContainer) !== source.endIdentity || String(range) !== source.rangeText) {
        invalidateVisual();
      }
    }
    function commit(capture) {
      if (!capture?.text.trim()) return false;
      range = capture.range;
      buffer = Object.freeze({text: capture.text, capturedAt: new Date().toISOString()});
      source = Object.freeze({rangeText: String(range), start: range.startContainer, end: range.endContainer,
        startOffset: range.startOffset, endOffset: range.endOffset,
        startIdentity: identity(range.startContainer), endIdentity: identity(range.endContainer)});
      render(range);
      // No document-wide mutation monitor or continuous animation. Observe
      // only the app root, and only while a committed underline exists.
      observer.observe(root, {subtree: true, childList: true, characterData: true,
        attributes: true, attributeFilter: ['data-record-key', 'data-record-field',
          'data-mcel-selection-key', 'data-mcel-selection-scope', 'data-mcel-region']});
      return true;
    }
    function cancelFrame() { if (frame) win.cancelAnimationFrame(frame); frame = 0; }
    function preview() {
      if (frame || !gesture?.dragging) return;
      frame = win.requestAnimationFrame(() => {
        frame = 0;
        if (gesture?.dragging) render(acquire()?.range);
      });
    }
    function pointerDown(e) {
      suppress = false;
      if (e.button !== 0 || e.pointerType !== 'mouse' || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !eligible(e.target)) return;
      clear();
      doc.getSelection()?.removeAllRanges();
      gesture = {id: e.pointerId, x: e.clientX, y: e.clientY, dragging: false};
      root.setAttribute(ATTR, 'acquiring');
    }
    function pointerMove(e) {
      if (!gesture || e.pointerId !== gesture.id) return;
      if (!(e.buttons & 1)) { cancelGesture(); return; }
      if (!gesture.dragging && Math.hypot(e.clientX - gesture.x, e.clientY - gesture.y) >= 4) {
        gesture.dragging = true;
        // The buffer owns accepted acquisition; Chrome consumes this signal.
        root.setAttribute(DRAGGING, 'true');
      }
      preview();
    }
    function pointerUp(e) {
      if (!gesture || e.pointerId !== gesture.id) return;
      const dragged = gesture.dragging;
      const capture = dragged ? acquire() : null;
      gesture = null;
      cancelFrame();
      if (!commit(capture)) clear();
      // Even an unsuccessful drag must not accidentally activate a process row.
      if (dragged) { doc.getSelection()?.removeAllRanges(); suppress = true; }
      root.removeAttribute(DRAGGING);
      root.setAttribute(ATTR, 'ready');
    }
    function cancelGesture() {
      if (!gesture) return;
      gesture = null; cancelFrame(); clear();
      doc.getSelection()?.removeAllRanges();
      root.removeAttribute(DRAGGING);
      root.setAttribute(ATTR, 'ready');
    }
    function click(e) {
      if (suppress && e.detail > 0 && root.contains(e.target)) {
        e.preventDefault(); e.stopImmediatePropagation();
      }
      suppress = false;
    }
    function nativeCopyRequired() {
      const active = doc.activeElement;
      // All editing surfaces own their keyboard operations, even if collapsed.
      if (active?.closest(EDITORS)) return true;
      const s = doc.getSelection();
      return !!(s && !s.isCollapsed);
    }
    function synchronousCopy(text) {
      let handled = false;
      const handler = e => {
        if (!e.clipboardData) return;
        e.clipboardData.setData('text/plain', text);
        e.preventDefault(); e.stopImmediatePropagation(); handled = true;
      };
      win.addEventListener('copy', handler, true);
      try { return !!(doc.execCommand('copy') && handled); }
      catch (_) { return false; }
      finally { win.removeEventListener('copy', handler, true); }
    }
    async function copy() {
      if (!buffer?.text || destroyed) return false;
      const text = buffer.text;
      // Synchronous fallback first retains the trusted keyboard activation,
      // including inside the same-origin application iframe.
      if (synchronousCopy(text)) return true;
      try { await win.navigator.clipboard.writeText(text); return true; }
      catch (error) { console.warn('[MCEL Mouse Buffer] Clipboard unavailable', error); return false; }
    }
    function keyDown(e) {
      if (e.key === 'Escape' && (gesture || !nativeCopyRequired())) { cancelGesture(); clear(); return; }
      if (e.key.toLowerCase() !== 'c' || !e.ctrlKey || e.altKey || e.metaKey || e.shiftKey ||
          gesture || !buffer?.text || nativeCopyRequired()) return;
      e.preventDefault(); e.stopImmediatePropagation(); void copy();
    }
    win.addEventListener('pointerdown', pointerDown, opts);
    win.addEventListener('pointermove', pointerMove, opts);
    win.addEventListener('pointerup', pointerUp, opts);
    win.addEventListener('pointercancel', cancelGesture, opts);
    win.addEventListener('click', click, opts);
    win.addEventListener('keydown', keyDown, opts);
    win.addEventListener('blur', cancelGesture, opts);
    doc.addEventListener('selectionchange', preview, opts);
    doc.addEventListener('visibilitychange', () => { if (doc.hidden) cancelGesture(); }, opts);
    win.addEventListener('pagehide', event => {
      if(event.persisted){cancelGesture();clear();}else api.destroy();
    }, opts);
    const api = Object.freeze({
      get text() { return buffer?.text || ''; },
      copy, clear,
      inspect() {
        validate();
        return {application: appId, installed: root.isConnected && !destroyed,
          populated: !!buffer, text: buffer?.text || '', sourceStillVisible: !!range,
          nativeSelection: String(doc.getSelection() || ''),
          chrome: root.closest(`[${CHROME}]`)?.getAttribute(CHROME) || null};
      },
      destroy() {
        if (destroyed) return;
        cancelGesture(); destroyed = true; abort.abort(); cancelFrame(); clear();
        win.CSS.highlights.delete(NAME); root.removeAttribute(DRAGGING); root.removeAttribute(ATTR); style.remove();
        if (instances.get(doc)?.api === api) instances.delete(doc);
      }
    });
    instances.set(doc, {root, api});
    return api;
  }
  function release(root) {
    const instance=root && instances.get(root.ownerDocument);
    if(!instance || instance.root!==root)return false;
    instance.api.destroy();return true;
  }
  global.McelMouseBuffer = Object.freeze({install,release,get: doc => instances.get(doc || global.document)?.api || null});
})(window);
