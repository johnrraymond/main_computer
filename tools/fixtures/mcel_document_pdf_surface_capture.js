/* Diagnostic capture of a canonical MCEL Document Surface. No legacy app globals. */
(function(global){
  "use strict";
      function stripEditorOnlyPdfState(root) {
        root.querySelectorAll("[data-document-caret-marker], .mc-page-break-guide").forEach((element) => element.remove());
        root.querySelectorAll(".document-plugin-anchor-highlight").forEach((element) => {
          element.classList.remove("document-plugin-anchor-highlight");
        });
        root.querySelectorAll(".selected").forEach((element) => {
          element.classList.remove("selected");
        });
        root.querySelectorAll("[contenteditable], [draggable], [spellcheck]").forEach((element) => {
          element.removeAttribute("contenteditable");
          element.removeAttribute("draggable");
          element.removeAttribute("spellcheck");
        });
        root.querySelectorAll("[role], [aria-multiline], [tabindex], [title], [aria-label]").forEach((element) => {
          if (element.getAttribute("role") === "button" || element.getAttribute("role") === "textbox") element.removeAttribute("role");
          element.removeAttribute("aria-multiline");
          element.removeAttribute("tabindex");
          element.removeAttribute("title");
          element.removeAttribute("aria-label");
        });
        return root;
      }
      function copyComputedStylesForPdfVectorExport(source, target) {
        if (source.nodeType !== Node.ELEMENT_NODE || target.nodeType !== Node.ELEMENT_NODE) return;
        const computed = window.getComputedStyle(source);
        // Vector export uses the live paginated editor DOM as the source of truth.
        // Copy all computed properties, not only a small allow-list, so Chromium
        // prints the same typography, transforms, margins, wrapping, and object
        // placement that the user saw in the editor while keeping text/vector
        // content instead of embedding page screenshots.
        for (let index = 0; index < computed.length; index += 1) {
          const property = computed.item(index);
          const value = computed.getPropertyValue(property);
          if (value) target.style.setProperty(property, value, computed.getPropertyPriority(property));
        }
        const sourceChildren = Array.from(source.childNodes);
        const targetChildren = Array.from(target.childNodes);
        sourceChildren.forEach((sourceChild, index) => {
          const targetChild = targetChildren[index];
          if (sourceChild && targetChild) copyComputedStylesForPdfVectorExport(sourceChild, targetChild);
        });
      }
      function cloneLivePageForPdfVectorExport(page, index, targetSize) {
        const clone = page?.cloneNode?.(true);
        if (!clone) return null;
        copyComputedStylesForPdfVectorExport(page, clone);
        stripEditorOnlyPdfState(clone);
        clone.removeAttribute("id");
        clone.setAttribute("data-vector-live-page", String(index));
        clone.style.margin = "0";
        clone.style.border = "0";
        clone.style.borderRadius = "0";
        clone.style.boxShadow = "none";
        clone.style.outline = "0";
        clone.style.transform = "none";
        clone.style.transformOrigin = "top left";
        clone.style.position = "relative";
        clone.style.left = "auto";
        clone.style.top = "auto";
        clone.style.right = "auto";
        clone.style.bottom = "auto";
        clone.style.width = `${Math.max(1, Math.round(targetSize.widthPx))}px`;
        clone.style.height = `${Math.max(1, Math.round(targetSize.heightPx))}px`;
        clone.style.maxWidth = "none";
        clone.style.maxHeight = "none";
        clone.style.overflow = "hidden";
        clone.style.pageBreakAfter = "always";
        clone.style.breakAfter = "page";
        clone.style.webkitPrintColorAdjust = "exact";
        clone.style.printColorAdjust = "exact";
        return clone.outerHTML;
      }
      function cssPixelsToNumber(value) {
        const parsed = Number.parseFloat(String(value || "0"));
        return Number.isFinite(parsed) ? parsed : 0;
      }
      function measurePageCaptureBox(page, targetSize) {
        const rect = page.getBoundingClientRect();
        const computed = window.getComputedStyle(page);
        const targetWidth = Math.max(1, Math.round(targetSize.widthPx));
        const targetHeight = Math.max(1, Math.round(targetSize.heightPx));
        const offsetWidth = Math.round(page.offsetWidth || rect.width || targetWidth);
        const offsetHeight = Math.round(page.offsetHeight || rect.height || targetHeight);
        const clientWidth = Math.round(page.clientWidth || 0);
        const clientHeight = Math.round(page.clientHeight || 0);
        const borderTop = cssPixelsToNumber(computed.borderTopWidth);
        const borderRight = cssPixelsToNumber(computed.borderRightWidth);
        const borderBottom = cssPixelsToNumber(computed.borderBottomWidth);
        const borderLeft = cssPixelsToNumber(computed.borderLeftWidth);
        const sourceWidth = Math.max(1, offsetWidth || Math.round(rect.width) || targetWidth);
        const sourceHeight = Math.max(1, offsetHeight || Math.round(rect.height) || targetHeight);
        return {
          sourceWidth,
          sourceHeight,
          diagnostics: {
            offsetWidthPx: offsetWidth,
            offsetHeightPx: offsetHeight,
            clientWidthPx: clientWidth,
            clientHeightPx: clientHeight,
            rectWidthPx: Math.round(rect.width || 0),
            rectHeightPx: Math.round(rect.height || 0),
            computedBoxSizing: computed.boxSizing || "",
            computedBorderTopPx: borderTop,
            computedBorderRightPx: borderRight,
            computedBorderBottomPx: borderBottom,
            computedBorderLeftPx: borderLeft
          }
        };
      }
      async function freezeLivePageForPdfCapture(page, sourceWidth, sourceHeight) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
        const frozen = page.cloneNode(true);
        copyComputedStylesForPdfVectorExport(page, frozen);
        stripEditorOnlyPdfState(frozen);
        frozen.removeAttribute("id");
        frozen.setAttribute("xmlns", "http://www.w3.org/1999/xhtml");
        frozen.style.margin = "0";
        frozen.style.border = "0";
        frozen.style.borderRadius = "0";
        frozen.style.boxShadow = "none";
        frozen.style.outline = "0";
        frozen.style.transform = "none";
        frozen.style.transformOrigin = "top left";
        frozen.style.boxSizing = "border-box";
        frozen.style.width = `${sourceWidth}px`;
        frozen.style.height = `${sourceHeight}px`;
        frozen.style.maxWidth = "none";
        frozen.style.overflow = "hidden";
        return frozen;
      }
      function svgToImage(svgText) {
        return new Promise((resolve, reject) => {
          const blob = new Blob([svgText], {type: "image/svg+xml;charset=utf-8"});
          const url = URL.createObjectURL(blob);
          const image = new Image();
          image.onload = () => {
            URL.revokeObjectURL(url);
            resolve(image);
          };
          image.onerror = () => {
            URL.revokeObjectURL(url);
            reject(new Error("Live page image capture failed while loading SVG snapshot."));
          };
          image.src = url;
        });
      }
      function utf8ToBase64(value) {
        const bytes = new TextEncoder().encode(String(value || ""));
        const chunkSize = 0x8000;
        let binary = "";
        for (let offset = 0; offset < bytes.length; offset += chunkSize) {
          const chunk = bytes.subarray(offset, offset + chunkSize);
          binary += String.fromCharCode(...chunk);
        }
        return btoa(binary);
      }
      function svgDataUrl(svgText) {
        return `data:image/svg+xml;base64,${utf8ToBase64(svgText)}`;
      }
      function pdfCaptureErrorMessage(error) {
        return error?.message ? String(error.message) : String(error || "unknown capture error");
      }
      function canvasToPngDataUrl(canvas) {
        return new Promise((resolve, reject) => {
          if (!canvas.toBlob) {
            try {
              resolve(canvas.toDataURL("image/png"));
            } catch (error) {
              reject(error);
            }
            return;
          }
          canvas.toBlob((blob) => {
            if (!blob) {
              reject(new Error("Live page image capture failed while encoding PNG."));
              return;
            }
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ""));
            reader.onerror = () => reject(reader.error || new Error("Live page image capture failed while reading PNG."));
            reader.readAsDataURL(blob);
          }, "image/png");
        });
      }
      async function captureLivePagePngForPdf(page, index, targetSize) {
        const targetWidth = Math.max(1, Math.round(targetSize.widthPx));
        const targetHeight = Math.max(1, Math.round(targetSize.heightPx));
        const {sourceWidth, sourceHeight, diagnostics} = measurePageCaptureBox(page, targetSize);
        const frozen = await freezeLivePageForPdfCapture(page, sourceWidth, sourceHeight);
        const serialized = new XMLSerializer().serializeToString(frozen);
        const scaleX = targetWidth / sourceWidth;
        const scaleY = targetHeight / sourceHeight;
        const svgText = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${targetWidth}" height="${targetHeight}" viewBox="0 0 ${targetWidth} ${targetHeight}">
  <foreignObject x="0" y="0" width="${targetWidth}" height="${targetHeight}">
    <div xmlns="http://www.w3.org/1999/xhtml" style="width:${sourceWidth}px;height:${sourceHeight}px;overflow:hidden;transform-origin:0 0;transform:scale(${scaleX}, ${scaleY});">
      ${serialized}
    </div>
  </foreignObject>
</svg>`;
        const snapshot = {
          index,
          svgDataUrl: svgDataUrl(svgText),
          widthPx: targetWidth,
          heightPx: targetHeight,
          sourceWidthPx: sourceWidth,
          sourceHeightPx: sourceHeight,
          scaleX,
          scaleY,
          ...diagnostics,
          method: "client-svg-foreignobject-snapshot"
        };
        try {
          const image = await svgToImage(svgText);
          const canvas = document.createElement("canvas");
          canvas.width = targetWidth;
          canvas.height = targetHeight;
          const context = canvas.getContext("2d", {alpha: false});
          if (!context) throw new Error("Live page image capture failed: 2D canvas is not available.");
          context.fillStyle = "#f7f4eb";
          context.fillRect(0, 0, targetWidth, targetHeight);
          context.drawImage(image, 0, 0, targetWidth, targetHeight);
          const dataUrl = await canvasToPngDataUrl(canvas);
          return {
            ...snapshot,
            dataUrl,
            svgDataUrl: undefined,
            method: "client-svg-foreignobject-png"
          };
        } catch (error) {
          return {
            ...snapshot,
            method: "client-svg-foreignobject-backend-rasterize",
            clientPngError: pdfCaptureErrorMessage(error)
          };
        }
      }
      async function capture(surface, root, {vector = true, raster = true} = {}) {
        if (!surface?.getState || !root?.matches('[data-mcel-document-surface]')) throw Error('PDF_PROOF_SURFACE_REQUIRED');
        const before = surface.getState();
        if (root.dataset.mcelDocumentSurface !== before.instanceId) throw Error('PDF_PROOF_SURFACE_MISMATCH');
        if (before.layout.view.mode !== 'paged') throw Error('PDF_PROOF_PAGED_MODE_REQUIRED');
        if (document.fonts?.ready) await document.fonts.ready;
        await new Promise(resolve => requestAnimationFrame(resolve));
        const pages = surface.getExportPages();
        const live = [...root.querySelectorAll('.document-canvas > .mc-page')];
        if (!live.length || live.length !== pages.length || live.length > 100) throw Error('PDF_PROOF_PAGE_LIMIT_OR_MISMATCH');
        const size = McelDocumentEngine.documentLayoutSize(before.layout);
        const vectorPages = vector ? live.map((page,i) => ({index:i+1,widthPx:size.widthPx,heightPx:size.heightPx,source:'client-live-dom-page-html',html:cloneLivePageForPdfVectorExport(page,i+1,size)})) : [];
        const pageImages = [];
        if (raster) for (const [i,page] of live.entries()) pageImages.push(await captureLivePagePngForPdf(page,i+1,size));
        const after = surface.getState();
        if (before.revision !== after.revision || JSON.stringify(before.layout)!==JSON.stringify(after.layout) || before.html!==after.html || live.some((p,i)=>root.querySelectorAll('.document-canvas > .mc-page')[i]!==p)) throw Error('PDF_PROOF_SNAPSHOT_CHANGED');
        if (JSON.stringify(pages)!==JSON.stringify(surface.getExportPages())) throw Error('PDF_PROOF_PAGINATION_CHANGED');
        return {contentHtml:before.html,layoutState:before.layout,pages,vectorPages,pageImages,vectorPageSource:'client-live-dom-page-html',pageImageSource:'client-live-dom',devicePixelRatio:window.devicePixelRatio||1};
      }
  global.McelDocumentPdfSurfaceCapture=Object.freeze({capture});
})(window);
