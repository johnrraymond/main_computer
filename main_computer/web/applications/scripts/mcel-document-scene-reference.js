/* Reusable, opt-in scene reference utilities extracted from the retired Document
 * Editor. Not a document controller, importer, or registered surface capability.
 * Callers must supply scene authority and a viewer; this module performs no IO,
 * draft changes, global event subscriptions, or implicit viewer mounts. */
(function (global) {
  "use strict";
  function normalizeProjectId(projectId = "") {
    const clean = String(projectId || "webgl-demo").replace(/\\/g, "/").split("/").filter(Boolean).join("-");
    return clean.replace(/[^a-zA-Z0-9_.-]/g, "-") || "webgl-demo";
  }
  function normalizeSceneId(sceneId = "") {
    return String(sceneId || "default-empty-scene").trim() || "default-empty-scene";
  }
  function normalizeMode(mode) { return mode === "snapshot" ? "snapshot" : "live"; }

  // Read persisted references only, never the viewer's generated children.
  function readReference(element) {
    const d = element?.dataset;
    if (element?.tagName !== "FIGURE" || !d || !["scene-embed", "game-scene-plugin"].includes(d.docObject)) {
      throw Error("DOCUMENT_SCENE_REFERENCE_UNSUPPORTED");
    }
    const kind = d.docObject;
    const objectId = String(d.docObjectId || "");
    if (!objectId || !d.sceneId || (kind === "game-scene-plugin" && !d.projectId)) {
      throw Error("DOCUMENT_SCENE_REFERENCE_INCOMPLETE");
    }
    return Object.freeze({kind, objectId, sceneId: normalizeSceneId(d.sceneId),
      mode: normalizeMode(d.sceneEmbedMode || d.gameSceneMode),
      ...(kind === "game-scene-plugin" ? {projectId: normalizeProjectId(d.projectId)} : {})});
  }

  // Create a fresh, inert reference instead of stripping a mounted live viewer.
  function serializeReference(doc, reference) {
    const {kind, objectId, sceneId, mode, projectId} = reference || {};
    if (!["scene-embed", "game-scene-plugin"].includes(kind) || !objectId || !sceneId ||
        (kind === "game-scene-plugin" && !projectId)) throw Error("DOCUMENT_SCENE_REFERENCE_INCOMPLETE");
    const element = doc.createElement("figure");
    Object.assign(element.dataset, {docObject: kind, docObjectId: String(objectId), docObjectLayout: "paragraph",
      sceneId: normalizeSceneId(sceneId), sceneEmbedMode: normalizeMode(mode)});
    if (kind === "game-scene-plugin") {
      Object.assign(element.dataset, {docPlugin: "game-scene", documentPluginMount: "game-scene",
        gameScenePlugin: "true", projectId: normalizeProjectId(projectId), gameSceneMode: normalizeMode(mode)});
    } else element.dataset.sceneEmbed = "true";
    return element;
  }

  // Preserve lookup across active and archived scenes. Unlike the legacy app,
  // never silently substitute the first/active scene for a missing reference.
  function resolveProjectScene(project, sceneId, normalizeScene) {
    const scenes = Array.isArray(project?.scenes) ? project.scenes : [];
    const archived = Array.isArray(project?.archivedScenes) ? project.archivedScenes : [];
    const id = String(sceneId ?? "").trim();
    const matches = [...scenes, ...archived].filter(scene => String(scene?.id ?? "") === id);
    if (!id || matches.length !== 1) throw Error("DOCUMENT_SCENE_REFERENCE_NOT_UNIQUE");
    const copy = JSON.parse(JSON.stringify(matches[0]));
    const result = normalizeScene ? normalizeScene(copy, id) : copy;
    if (String(result?.id ?? "") !== id) throw Error("DOCUMENT_SCENE_REFERENCE_MISMATCH");
    return result;
  }

  // Explicit viewer adapter only. The caller owns authorization, read ports,
  // refresh, disposal and the host element. Snapshot storage is not implemented.
  function mountViewer(host, reference, scene, viewer) {
    if (!host || !reference || !scene || String(scene.id ?? "") !== reference.sceneId ||
        !["scene-embed", "game-scene-plugin"].includes(reference.kind) || reference.mode !== "live" ||
        typeof viewer?.renderSceneSurface !== "function") throw Error("DOCUMENT_SCENE_VIEWER_UNSUPPORTED");
    const plugin = reference.kind === "game-scene-plugin";
    return viewer.renderSceneSurface(host, scene, {
      embedded: true, mode: plugin ? "document-game-scene-plugin" : "document-embed",
      label: `Embedded scene ${reference.sceneId}`, showLabels: false, enableClickMovement: false,
      ...(plugin ? {projectId: reference.projectId} : {})
    });
  }

  global.McelDocumentSceneReference = Object.freeze({readReference, serializeReference, resolveProjectScene, mountViewer});
})(typeof globalThis !== "undefined" ? globalThis : window);
