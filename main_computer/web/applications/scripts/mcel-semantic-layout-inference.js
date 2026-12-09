/* Shared semantic-to-grid inference for host-bound MCEL application workspaces.
 * Consumes generated semanticSurface + layoutGrammar, not app IDs or CSS plans.
 * Does not mutate semantic source or authorize application operations.
 */
(function (global) {
  "use strict";

  const SCHEMA = "mcel.inferred-workspace-layout.v1";
  function fail(message) { throw new Error(`MCEL semantic layout: ${message}`); }
  function value(value) { return String(value == null ? "" : value).trim(); }
  function finitePositive(value) { return Number.isFinite(Number(value)) && Number(value) > 0; }
  function orderedUnique(items) { return [...new Set(items)]; }

  // Operational presentation is an explicit causal graph, not a role sort.
  // A review can follow one command and precede the next. No state, intent,
  // visibility or authorization is inferred from these presentation edges.
  const OPERATION_ROLES = Object.freeze(["objective","context","prerequisite",
    "input","command","review","result","state","history","diagnostic"]);
  function planOperationalPresentation(groups) {
    if (!Array.isArray(groups)) fail("operational groups required");
    const steps=new Map(), groupIds=new Set();
    const validId=id=>typeof id==="string" && id.length>0 && id.trim()===id;
    for(const group of groups){
      if(!group||!validId(group.id)||groupIds.has(group.id)||!Array.isArray(group.steps)||!group.steps.length)
        fail("invalid operational group: "+group?.id);
      groupIds.add(group.id);
      for(const step of group.steps){
        if(!step||!validId(step.id)||steps.has(step.id)||!OPERATION_ROLES.includes(step.role))
          fail("invalid or duplicate operational step: "+step?.id);
        if((step.after!==undefined&&!Array.isArray(step.after))||
            (step.remediation!==undefined&&!Array.isArray(step.remediation)))
          fail("invalid operational references: "+step.id);
        steps.set(step.id,{...step,group:group.id});
      }
    }
    for(const step of steps.values()){
      for(const id of step.after||[]){
        if(!steps.has(id)||steps.get(id).group!==step.group||id===step.id)
          fail("invalid local ordering edge: "+step.id+" after "+id);
      }
      for(const id of step.remediation||[]){
        if(step.role!=="prerequisite"||steps.get(id)?.role!=="command")
          fail("invalid remediation relationship: "+step.id+" -> "+id);
      }
    }
    return groups.map(group=>{
      const pending=group.steps.slice(), order=[], emitted=new Set();
      while(pending.length){
        const index=pending.findIndex(step=>(step.after||[]).every(id=>emitted.has(id)));
        if(index<0)fail("cyclic operational ordering: "+group.id);
        const [step]=pending.splice(index,1);order.push(step.id);emitted.add(step.id);
      }
      return {id:group.id,order};
    });
  }
  // Authored compatibility surfaces use the same planner. Validate the whole
  // graph before touching DOM; move existing nodes only, before binding or focus.
  function mountOperationalPresentation(root) {
    const hosts=[...root.querySelectorAll("[data-mcel-operation-group]")];
    const nodes=new Map();
    const words=s=>String(s||"").trim().split(/\s+/).filter(Boolean);
    const groups=hosts.map(host=>({id:host.dataset.mcelOperationGroup,
      steps:[...host.children].map(node=>{
        const id=node.dataset.mcelOperationStep;
        if(!id||nodes.has(id))fail("unclassified or duplicate operational child: "+id);
        nodes.set(id,node);
        return {id,role:node.dataset.mcelOperationRole,after:words(node.dataset.mcelOperationAfter),
          remediation:words(node.dataset.mcelOperationRemediation)};
      })}));
    const plan=planOperationalPresentation(groups);
    for(const [i,group] of plan.entries()){
      const host=hosts[i];
      const actual=[...host.children].map(node=>node.dataset.mcelOperationStep);
      if(group.order.some((id,j)=>id!==actual[j]))
        for(const id of group.order)host.append(nodes.get(id));
    }
    return plan;
  }

  // Translate existing native IR into the same causal graph used by authored
  // surfaces. A guard observation is review/context, not an output of the
  // guarded command. Only unambiguous state producers supply result edges.
  function planNativeOperationalPresentation(regions, nodes, intents) {
    const ref=x=>typeof x?.ref==="string"?x.ref:"";
    const conditions=x=>!x?[]:Array.isArray(x.all)?x.all.flatMap(conditions):
      Array.isArray(x.any)?x.any.flatMap(conditions):[ref(x.state)].filter(Boolean);
    const groups=[], ambiguous=[];
    for(const region of regions.values()) {
      const members=(region.members||[]).map(m=>nodes.get(ref(m))).filter(Boolean);
      if(!members.length)continue;
      const commands=members.filter(n=>["control","form"].includes(n.nodeKind)&&intents.has(ref(n.intent)));
      const steps=members.map(n=>({id:n.id,role:commands.includes(n)?"command":
        n.nodeKind==="operation-evidence"?"diagnostic":"context",after:[]}));
      const byId=new Map(steps.map(s=>[s.id,s]));
      for(const n of members.filter(n=>n.nodeKind==="state-value")) {
        const state=ref(n.value?.state);if(!state)continue;
        const consumers=commands.filter(cmd=>conditions(cmd.enabledWhen).includes(state)||
          (intents.get(ref(cmd.intent)).requestArguments||[]).some(a=>ref(a.state)===state));
        const producers=commands.filter(cmd=>!consumers.includes(cmd)&&
          (intents.get(ref(cmd.intent)).resultBindings||[]).some(b=>ref(b.target)===state));
        if(consumers.length){byId.get(n.id).role="review";for(const cmd of consumers)byId.get(cmd.id).after.push(n.id);}
        if(producers.length===1){byId.get(n.id).after.push(producers[0].id);if(!consumers.length)byId.get(n.id).role="result";}
        else if(producers.length>1)ambiguous.push({region:region.id,node:n.id,reason:"multiple-producers"});
      }
      // A cyclic inferred graph is not an explicit contract: keep the original
      // sequence and report the ambiguity rather than making up a causal order.
      const group={id:region.id,steps};
      try{planOperationalPresentation([group]);groups.push(group);}
      catch(error){if(!String(error.message).includes("cyclic operational ordering"))throw error;
        ambiguous.push({region:region.id,reason:"cyclic-inferred-dependencies"});
        groups.push({id:region.id,steps:steps.map(step=>({...step,after:[]}))});}
    }
    // Native members can legitimately appear in multiple regions. Scope graph
    // identity to the region, then translate back to the original IR IDs.
    const scoped=groups.map(g=>({id:g.id,steps:g.steps.map(step=>({...step,
      id:JSON.stringify([g.id,step.id]),after:step.after.map(id=>JSON.stringify([g.id,id]))}))}));
    return {groups,plan:planOperationalPresentation(scoped).map(g=>({id:g.id,
      order:g.order.map(id=>JSON.parse(id)[1])})),ambiguous};
  }

  function inferWorkspaceLayout({semanticSurface, layoutGrammar, mode, width, visibleRegions, gap = 12, forceSingleColumn = false}) {
    if (!semanticSurface || !layoutGrammar || !Array.isArray(semanticSurface.regions)
        || !Array.isArray(layoutGrammar.regions)) fail("semantic regions and layout relationships are required");
    if (!finitePositive(width) || !Number.isFinite(gap) || gap < 0) fail("available width and gap must be valid");
    const regions = new Map(semanticSurface.regions.map(region => [value(region.id), region]));
    const grammar = new Map(layoutGrammar.regions.map(region => [value(region.id), region]));
    const primary = [...regions.values()].filter(region => region.primary === true);
    if (primary.length !== 1 || !grammar.has(primary[0].id)) fail("exactly one declared primary work surface is required");
    // A primary surface may itself be a workspace (Calculator), or a leaf
    // inside a larger workspace (Code Editor). Find its closest ancestor with
    // multiple content children; never hard-code application IDs or zones.
    const parents = new Map();
    for (const parent of grammar.values()) {
      for (const child of parent.children || []) {
        if (parents.has(child)) fail(`region has multiple layout parents: ${child}`);
        parents.set(child, parent.id);
      }
    }
    let focusChild = primary[0].id;
    let workspace = grammar.get(focusChild);
    const visited = new Set();
    while (!Array.isArray(workspace.children) || workspace.children.length < 2) {
      if (visited.has(workspace.id)) fail("cyclic layout region hierarchy");
      visited.add(workspace.id);
      const parentId = parents.get(workspace.id);
      if (!parentId || !grammar.has(parentId)) fail("primary surface needs a workspace with multiple children");
      focusChild = workspace.id;
      workspace = grammar.get(parentId);
    }
    const childIds = workspace.children || [];
    if (!Array.isArray(childIds) || childIds.length === 0 || orderedUnique(childIds).length !== childIds.length) {
      fail("workspace requires unique declared child relationships");
    }
    const visible = visibleRegions == null ? null : new Set(visibleRegions);
    const constraints = new Map();
    for (const constraint of layoutGrammar.constraints || []) {
      if (!value(constraint.selector)) continue;
      if (finitePositive(constraint.minWidth)) {
        constraints.set(value(constraint.selector), Math.max(constraints.get(value(constraint.selector)) || 0, Number(constraint.minWidth)));
      }
    }
    const active = [];
    for (const id of childIds) {
      const region = regions.get(id);
      if (!region || !grammar.has(id) || !value(region.selector)) fail(`undeclared workspace child: ${id}`);
      if (visible && !visible.has(id)) continue;
      const modes = Array.isArray(region.focusModes) ? region.focusModes : [];
      const focus = modes.includes(mode) || (id === focusChild && primary[0].id !== workspace.id);
      const context = region.presentationRole === "context";
      const minWidth = constraints.get(value(region.selector)) || 240;
      active.push({id, selector: value(region.selector), minWidth, focus, context});
    }
    if (!active.length) fail("no active workspace children");
    // Semantic focus determines precedence. Order in the declaration is the
    // stable tie-breaker; no screen coordinates or application IDs are read.
    active.sort((a, b) => Number(b.focus) - Number(a.focus) || Number(a.context) - Number(b.context));
    const rows = [];
    let row = [], needed = 0;
    for (const item of active) {
      const extra = item.minWidth + (row.length ? gap : 0);
      if (row.length && (forceSingleColumn || needed + extra > width)) {
        rows.push(row); row = []; needed = 0;
      }
      row.push(item); needed += item.minWidth + (row.length > 1 ? gap : 0);
    }
    if (row.length) rows.push(row);
    const columns = Math.max(...rows.map(row => row.length));
    const tracks = Array.from({length: columns}, (_, index) => Math.max(...rows.filter(row => row[index]).map(row => row[index].minWidth)));
    // We use row-local fractional tracks via nested minmax() proportions only
    // when every row is the same shape; otherwise equal tracks preserve the
    // exact spanning relation of narrower rows.
    const templateRows = rows.map(row => {
      const cells = row.map(item => value(item.id).replace(/[^a-zA-Z0-9_-]/g, "_"));
      while (cells.length < columns) cells.push(cells[cells.length - 1]);
      return `"${cells.join(" ")}"`;
    });
    const minimumColumns = tracks.reduce((sum, track) => sum + track, 0) + gap * (columns - 1);
    // When a mixed-width row would not fit with shared grid tracks, reduce
    // column count instead of producing overflow or losing primary content.
    if (minimumColumns > width && columns > 1) {
      return inferWorkspaceLayout({semanticSurface, layoutGrammar, mode, width, visibleRegions,
        gap, forceSingleColumn: true});
    }
    const deficit = active.filter(item => item.minWidth > width).map(item => item.id);
    return Object.freeze({schema: SCHEMA, mode: value(mode), width: Number(width),
      workspaceSelector: value(workspace.selector),
      rows: rows.map(items => items.map(item => item.id)),
      order: active.map(item => item.id),
      areas: Object.fromEntries(active.map(item => [item.id, value(item.id).replace(/[^a-zA-Z0-9_-]/g, "_")])),
      gridTemplateAreas: templateRows.join(" "),
      gridTemplateColumns: tracks.map(min => `minmax(${Math.min(min, Number(width))}px, 1fr)`).join(" "),
      gap, unmetMinWidth: deficit,
      selectors: Object.fromEntries(active.map(item => [item.id, item.selector]))});
  }

  // Form geometry is a hard input to Layout, not a browser correction loop.
  // CSS supplies the *used* rounded rectangle and the existing spacing;
  // Layout computes one safe content rectangle before committing the new
  // geometry. Normal-flow content is guaranteed to fit the corner interior
  // when it stays within the resulting CSS content box. Unsupported paint
  // geometries are diagnosed instead of being hidden/clipped.
  const FORM_SHAPE_SCHEMA = "mcel.form-shape-layout.v1";
  const formShapeOriginals = new WeakMap();
  const FORM_INSET_RATIO = 1 - 1 / Math.sqrt(2);
  const formSides = ["Top", "Right", "Bottom", "Left"];
  const formPadding = side => `padding${side}`;
  const formBorder = side => `border${side}Width`;
  const cssPixels = source => {
    const n = Number.parseFloat(source);
    return Number.isFinite(n) && n >= 0 ? n : NaN;
  };
  function cornerPair(value, width, height) {
    const components = String(value || "0").trim().split(/\s+/);
    if (!components.length || components.length > 2) return null;
    const resolve = (unit, dimension) => {
      if (/^-?\d+(?:\.\d+)?%$/.test(unit)) return parseFloat(unit) * dimension / 100;
      if (/^-?\d+(?:\.\d+)?px$/.test(unit) || unit === "0") return parseFloat(unit);
      return NaN;
    };
    const x = resolve(components[0], width);
    const y = resolve(components[1] || components[0], height);
    return x >= 0 && y >= 0 && Number.isFinite(x) && Number.isFinite(y) ? {x,y} : null;
  }
  function formUsedCorners(styles, width, height) {
    const corners = {
      tl:cornerPair(styles.borderTopLeftRadius,width,height),
      tr:cornerPair(styles.borderTopRightRadius,width,height),
      br:cornerPair(styles.borderBottomRightRadius,width,height),
      bl:cornerPair(styles.borderBottomLeftRadius,width,height)
    };
    if (Object.values(corners).some(pair => pair === null)) return null;
    // CSS Backgrounds and Borders: scale every radius by the same factor
    // when adjacent radii would exceed an edge. This handles pills and
    // asymmetric elliptical corners without an arbitrary radius cap.
    let scale = 1;
    const limits = [[width,corners.tl.x + corners.tr.x],
      [height,corners.tr.y + corners.br.y],
      [width,corners.bl.x + corners.br.x],
      [height,corners.tl.y + corners.bl.y]];
    for (const [size,sum] of limits) if (sum > 0) scale = Math.min(scale,size / sum);
    for (const corner of Object.values(corners)) {corner.x *= scale;corner.y *= scale;}
    return corners;
  }
  function minimumFormInsets({width,height,radii,borders}) {
    if (!(width > 0 && height > 0) || !radii ||
        !Array.isArray(borders) || borders.length !== 4 || borders.some(v => !(v >= 0)))
      return null;
    // At a rounded corner (rx,ry), the interior point along the diagonal
    // lies at (rx*(1-1/sqrt(2)), ry*(1-1/sqrt(2))). Insets that meet
    // these bounds on BOTH axes contain a rectangular content box entirely
    // within the quarter ellipse. Border thickness already supplies part
    // of the clearance; padding must supply only the remainder.
    const inset = [
      FORM_INSET_RATIO * Math.max(radii.tl.y,radii.tr.y),
      FORM_INSET_RATIO * Math.max(radii.tr.x,radii.br.x),
      FORM_INSET_RATIO * Math.max(radii.bl.y,radii.br.y),
      FORM_INSET_RATIO * Math.max(radii.tl.x,radii.bl.x)
    ];
    return inset.map((n,i) => Math.ceil(Math.max(0,n - borders[i]) * 64) / 64);
  }
  function clearFormShapeLayout(root) {
    const prior = formShapeOriginals.get(root);
    if (!prior) return 0;
    for (const record of prior) {
      for (const [property,old] of record.properties) {
        if (old.value) record.element.style.setProperty(property,old.value,old.priority);
        else record.element.style.removeProperty(property);
      }
    }
    formShapeOriginals.delete(root);
    return prior.length;
  }
  function evaluateFormShapeLayout({root,containers}={}) {
    if (!root?.ownerDocument || !Array.isArray(containers))
      fail("Form shape evaluation requires a root and declared shape containers");
    const win = root.ownerDocument.defaultView;
    const records=[],violations=[];
    const seen = new Set();
    for (const element of containers) {
      if (seen.has(element) || (element !== root && !root.contains(element))) continue;
      seen.add(element);
      if (!element?.isConnected || element === root ||
          element.hasAttribute("data-mcel-natural-layout") ||
          element.querySelector(':scope > [data-mcel-natural-scroller]')) continue;
      const style=win.getComputedStyle(element);
      // Controls and explicit scrollports own different layout obligations.
      if (element.matches('button,input,textarea,select,[role="button"],[role="tab"],'+
          '[data-mcel-natural-scroller]') || style.display === "none" ||
          style.display === "contents") continue;
      const children=[...element.children].filter(child=>{
        const s=win.getComputedStyle(child);
        return s.display!=="none" && s.visibility!=="hidden";
      });
      if (!children.length) continue;
      if (children.some(child=>{
        const s=win.getComputedStyle(child);
        return ["absolute","fixed"].includes(s.position) ||
          s.transform!=="none" || formSides.some(side=>cssPixels(s[`margin${side}`]) < 0);
      })) {
        violations.push({code:"unsupported-form-content-geometry",node:element});
        continue;
      }
      const box=element.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      const radii=formUsedCorners(style,box.width,box.height);
      if (!radii) {
        violations.push({code:"unsupported-form-corner",node:element});
        continue;
      }
      if (Object.values(radii).every(pair=>pair.x===0 || pair.y===0)) continue;
      // A normally flowed panel may grow when clearance is applied. The
      // initially *used* radius is therefore not a valid upper bound for
      // its final shape. Pixel radii are fixed upper bounds regardless of
      // that growth; percentage radii are not, so require an explicit
      // size contract rather than claiming a false containment proof.
      const cornerValues=[style.borderTopLeftRadius,style.borderTopRightRadius,
        style.borderBottomRightRadius,style.borderBottomLeftRadius];
      if (cornerValues.some(v=>String(v).includes("%"))) {
        violations.push({code:"form-dynamic-radius-needs-size-contract",node:element});
        continue;
      }
      const declared=cornerValues.map(v=>cornerPair(v,box.width,box.height));
      if (!declared.every(Boolean)) {
        violations.push({code:"unsupported-form-corner",node:element});
        continue;
      }
      for (const [key,corner] of [["tl",declared[0]],["tr",declared[1]],
           ["br",declared[2]],["bl",declared[3]]]) radii[key] = corner;
      const borders=formSides.map(side=>cssPixels(style[formBorder(side)]));
      const padding=formSides.map(side=>cssPixels(style[formPadding(side)]));
      const needed=minimumFormInsets({width:box.width,height:box.height,radii,borders});
      if (!needed || padding.some(n=>!Number.isFinite(n))) {
        violations.push({code:"unresolved-form-metrics",node:element});
        continue;
      }
      const proposed=padding.map((p,i)=>Math.max(p,needed[i]));
      const extraX=proposed[1]-padding[1]+proposed[3]-padding[3];
      const extraY=proposed[0]-padding[0]+proposed[2]-padding[2];
      // Infeasibility is explicit: do not reduce controls below their
      // original minimum content space or turn the parent into a clipper.
      const availableWidth=box.width-borders[1]-borders[3]-proposed[1]-proposed[3];
      const availableHeight=box.height-borders[0]-borders[2]-proposed[0]-proposed[2];
      const authoredHeight=element.style.getPropertyValue("height").trim();
      const canGrowVertically=!authoredHeight || authoredHeight==="auto";
      if (availableWidth <= 0 || (!canGrowVertically && availableHeight <= 0)) {
        violations.push({code:"form-shape-space-infeasible",node:element,needed,availableWidth,availableHeight});
        continue;
      }
      if (extraX > 1/64 || extraY > 1/64) {
        records.push({element,base:padding,committed:proposed,required:needed,
          addedWidth:extraX,addedHeight:extraY});
      }
    }
    return {schema:FORM_SHAPE_SCHEMA,status:violations.length?"partial":"feasible",records,violations};
  }
  function applyFormShapeLayout({root,containers}={}) {
    if (!root) fail("Form shape layout root is required");
    // Idempotence: the next plan always starts from authored CSS, not the
    // previous profile's negotiated padding. There are NO retry passes.
    clearFormShapeLayout(root);
    const plan=evaluateFormShapeLayout({root,containers});
    const originals=[];
    for (const record of plan.records) {
      const properties=new Map();
      for (let i=0;i<formSides.length;i++) {
        if (record.committed[i] <= record.base[i] + 1/64) continue;
        const prop=`padding-${formSides[i].toLowerCase()}`;
        properties.set(prop,{value:record.element.style.getPropertyValue(prop),
          priority:record.element.style.getPropertyPriority(prop)});
        record.element.style.setProperty(prop,`${record.committed[i]}px`,"important");
      }
      if (properties.size) originals.push({element:record.element,properties});
    }
    if (originals.length) formShapeOriginals.set(root,originals);
    return {schema:plan.schema,status:plan.status,adjusted:originals.length,
      violations:plan.violations,requests:plan.records.map(r=>({
        node:r.element.getAttribute("data-mcel-region") || r.element.getAttribute("data-mcel-node") || null,
        requiredInsets:r.required,addedWidth:r.addedWidth,addedHeight:r.addedHeight}))};
  }

  // Executable structural-CSS contract v1. Opted-in nested grids use semantic
  // child controls and browser measurements. Application CSS is a candidate,
  // never a source of proof that labels fit. No application-name branches.
  const ADAPTIVE_SCHEMA = "mcel.adaptive-control-grid.v1";
  const adaptiveObservers = new WeakMap();
  const adaptiveOriginalStyles = new WeakMap();
  const adaptiveGroupOriginalStyles = new WeakMap();
  function gridTrackCount(columns) {
    return (String(columns).match(/(?:\d+(?:\.\d+)?)px/g) || []).length;
  }
  function atomicLabelLines(element) {
    const document = element?.ownerDocument;
    if (!document?.createTreeWalker || !document?.createRange) return {measured: false, split: []};
    const walker = document.createTreeWalker(element, document.defaultView?.NodeFilter?.SHOW_TEXT || 4);
    const range = document.createRange();
    const split = [];
    try {
      let node;
      while ((node = walker.nextNode())) {
        const source = String(node.data || "");
        for (const match of source.matchAll(/[A-Za-z]{2,}/g)) {
          const lines = [], fragments = [];
          for (let index = 0; index < match[0].length; index++) {
            range.setStart(node, match.index + index);
            range.setEnd(node, match.index + index + 1);
            const rect = range.getBoundingClientRect();
            if (!(rect.width > 0 && rect.height > 0)) continue;
            let line = lines.findIndex(y => Math.abs(y - rect.top) <= 2);
            if (line === -1) {line = lines.length; lines.push(rect.top); fragments.push("");}
            fragments[line] += match[0][index];
          }
          if (fragments.length > 1) split.push({word: match[0], fragments});
        }
      }
    } finally {range.detach?.();}
    return {measured: true, split};
  }
  function eligibleControl(element) {
    return !!element?.matches?.('button, [role="button"]');
  }
  function atomicFitRequired(element) {
    return !["allow-intraword-wrap", "multiline-anywhere"].includes(
      String(element.getAttribute("data-mcel-text-fit") || "").toLowerCase());
  }
  function adaptiveContract(container) {
    if (!container?.matches?.('[data-mcel-layout-role="adaptive-control-grid"]')) fail("adaptive grid must opt into the structural CSS contract");
    const maxColumns = Number(container.getAttribute("data-mcel-max-columns") || 4);
    const minTargetWidth = Number(container.getAttribute("data-mcel-min-target-width") || 40);
    if (!Number.isSafeInteger(maxColumns) || maxColumns < 1 || maxColumns > 16 ||
        !Number.isFinite(minTargetWidth) || minTargetWidth < 24 || minTargetWidth > 256) {
      fail("adaptive grid has invalid column or target-size obligations");
    }
    const children = [...container.children].filter(eligibleControl);
    if (!children.length || children.length !== container.children.length) fail("adaptive grid must contain direct actionable controls only");
    if (children.some(child => !String(child.textContent || "").trim())) fail("adaptive grid has an unlabeled control");
    return Object.freeze({schema: ADAPTIVE_SCHEMA, maxColumns, minTargetWidth,
      controls: children.map(el => String(el.getAttribute("data-mc-widget-id") || el.id || el.textContent.trim()))});
  }
  function gridControlEvidence(container, contract) {
    const controls = [...container.children];
    const widths = controls.map(el => {
      const r = el.getBoundingClientRect();
      const styles = el.ownerDocument.defaultView.getComputedStyle(el);
      return {label: String(el.textContent || "").trim(), width: r.width,
        height: r.height, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
        minTargetWidth: contract.minTargetWidth, atomicFitRequired: atomicFitRequired(el), css: {
          whiteSpace: styles.whiteSpace, overflowWrap: styles.overflowWrap, wordBreak: styles.wordBreak},
        text: atomicFitRequired(el) ? atomicLabelLines(el) : {measured: true, split: []}};
    });
    const failures = widths.flatMap(control => {
      const failed = [];
      if (!control.text.measured) failed.push("unavailable-text-measurement");
      if (control.text.split.length) failed.push("atomic-control-label-split");
      if (control.width + 0.5 < contract.minTargetWidth) failed.push("undersized-pointer-target");
      if (control.scrollWidth > control.clientWidth + 1) failed.push("control-content-overflow");
      return failed.map(code => ({control: control.label, code}));
    });
    const s = container.ownerDocument.defaultView.getComputedStyle(container);
    return {width: container.getBoundingClientRect().width, columns: s.gridTemplateColumns,
      observedColumns: gridTrackCount(s.gridTemplateColumns), controls: widths, failures};
  }
  function previewAdaptiveCandidate(container, contract, columns) {
    // This temporary rendering lives inside the original styling context. It
    // is inert, offscreen and removed in finally; the application DOM/CSS is
    // never changed by a rejected candidate.
    const preview = container.cloneNode(true);
    preview.removeAttribute("id");
    preview.setAttribute("aria-hidden", "true");
    preview.setAttribute("inert", "");
    preview.setAttribute("data-mcel-layout-preview", "true");
    preview.style.setProperty("position", "fixed", "important");
    preview.style.setProperty("left", "-100000px", "important");
    preview.style.setProperty("top", "0px", "important");
    preview.style.setProperty("width", `${container.getBoundingClientRect().width}px`, "important");
    preview.style.setProperty("box-sizing", "border-box", "important");
    preview.style.setProperty("pointer-events", "none", "important");
    preview.style.setProperty("grid-template-columns", `repeat(${columns}, minmax(0, 1fr))`, "important");
    // The candidate contract prohibits splitting words; the width check
    // independently rejects clipping introduced by that prohibition.
    for (const button of preview.children) {
      if (!atomicFitRequired(button)) continue;
      button.style.setProperty("white-space", "nowrap", "important");
      button.style.setProperty("overflow-wrap", "normal", "important");
      button.style.setProperty("word-break", "normal", "important");
    }
    container.parentElement.appendChild(preview);
    try {
      const evidence = gridControlEvidence(preview, contract);
      const accepted = evidence.observedColumns === columns && evidence.failures.length === 0;
      return {columns, accepted, evidence,
        repairConceptIds: ["preserve-atomic-control-label", "reconsider-parent-track-allocation"],
        status: accepted ? "verified" : "rejected", applicationAuthorized: false};
    } finally {preview.remove();}
  }
  function evaluateAdaptiveControlGrid(container) {
    const contract = adaptiveContract(container);
    const original = gridControlEvidence(container, contract);
    const candidates = [];
    // Max-column search preserves density, while each candidate is validated
    // in the actual browser (not accepted from an arithmetic width estimate).
    for (let columns = Math.min(contract.maxColumns, contract.controls.length); columns >= 1; columns--) {
      candidates.push(previewAdaptiveCandidate(container, contract, columns));
    }
    const accepted = candidates.find(candidate => candidate.accepted) || null;
    return {schema: ADAPTIVE_SCHEMA, contract, original, candidates,
      acceptedColumns: accepted?.columns || null,
      status: accepted ? "candidate-verified" : "unsatisfied",
      applicationAuthorized: false, sourceMutationAuthorized: false};
  }
  function applyAdaptiveControlGrid(container, evaluation) {
    if (!container || evaluation?.schema !== ADAPTIVE_SCHEMA) fail("a verified CSS contract evaluation is required");
    if (!evaluation.acceptedColumns || evaluation.status !== "candidate-verified") {
      return {status: "refused", reason: "no-verified-candidate", evaluation};
    }
    const verifiedAtApply = previewAdaptiveCandidate(container, adaptiveContract(container), evaluation.acceptedColumns);
    if (!verifiedAtApply.accepted) {
      return {status: "refused", reason: "candidate-stale-or-invalid", observed: verifiedAtApply.evidence, evaluation};
    }
    if (!adaptiveOriginalStyles.has(container)) {
      adaptiveOriginalStyles.set(container, {container: container.style.cssText,
        children: [...container.children].map(child => child.style.cssText)});
    }
    const original = adaptiveOriginalStyles.get(container);
    // Retain the last accepted state if a new candidate fails validation.
    const before = {container: container.style.cssText, children: [...container.children].map(el => el.style.cssText)};
    container.style.setProperty("grid-template-columns", `repeat(${evaluation.acceptedColumns}, minmax(0, 1fr))`, "important");
    for (const button of container.children) {
      if (!atomicFitRequired(button)) continue;
      button.style.setProperty("white-space", "nowrap", "important");
      button.style.setProperty("overflow-wrap", "normal", "important");
      button.style.setProperty("word-break", "normal", "important");
    }
    const observed = gridControlEvidence(container, evaluation.contract);
    if (observed.observedColumns !== evaluation.acceptedColumns || observed.failures.length) {
      container.style.cssText = before.container;
      [...container.children].forEach((button, i) => {button.style.cssText = before.children[i];});
      container.dataset.mcelLayoutProof = "refused";
      return {status: "refused", reason: "rendered-layout-failed", observed, evaluation};
    }
    // Diagnostic independence: the layout engine does not get to declare its
    // own visual-fit evidence sufficient when the separate detector is loaded.
    const independentDetector = global.McelSelfDiagnosis?._private?.detectAtomicControlLabelSplits;
    let independentDiagnostics = "unavailable";
    if (typeof independentDetector === "function") {
      let independentViolations;
      try { independentViolations = independentDetector(container, {}); }
      catch (error) { independentViolations = [{type: "diagnostic-unavailable", detail: String(error)}]; }
      if (!Array.isArray(independentViolations) || independentViolations.length) {
        container.style.cssText = before.container;
        [...container.children].forEach((button, i) => {button.style.cssText = before.children[i];});
        container.dataset.mcelLayoutProof = "refused";
        return {status: "refused", reason: "independent-diagnostic-rejected",
          independentViolations, observed, evaluation};
      }
      independentDiagnostics = "pass";
    }
    container.dataset.mcelLayoutProof = independentDiagnostics === "pass" ? "pass" : "observed-only";
    container.dataset.mcelLayoutAuthority = "mcel-structural-css";
    container.dataset.mcelLayoutColumns = String(evaluation.acceptedColumns);
    return {status: "pass", observed, evaluation, independentDiagnostics,
      sourceMutationAuthorized: false, previousAuthoredCSS: original.container};
  }

  // A parent can delegate its two-track allocation along with its nested
  // adaptive grid. A locally valid grid is not sufficient evidence that the
  // layout of the whole group is efficient or that its sibling remains usable.
  // This contract is structural, opted in, and independent of application ids.
  const GROUP_SCHEMA = "mcel.adaptive-control-group.v1";
  function adaptiveGroupContract(group) {
    if (!group?.matches?.('[data-mcel-layout-role="adaptive-control-group"]'))
      fail("adaptive control group must opt into the structural CSS contract");
    if (group.children.length !== 2) fail("adaptive control group requires exactly two direct regions");
    const index = [...group.children].findIndex(child =>
      child.matches('[data-mcel-layout-role="adaptive-control-grid"]'));
    if (index < 0 || [...group.children].filter(child =>
      child.matches('[data-mcel-layout-role="adaptive-control-grid"]')).length !== 1)
      fail("adaptive control group requires exactly one direct adaptive grid");
    if (group.ownerDocument.defaultView.getComputedStyle(group).display !== "grid") fail("adaptive control group requires CSS grid");
    return {schema: GROUP_SCHEMA, index, grid: group.children[index],
      sibling: group.children[1 - index], gridContract: adaptiveContract(group.children[index])};
  }
  function candidateGroupEvidence(group, contract, columns) {
    const grid = group.children[contract.index];
    const sibling = group.children[1 - contract.index];
    const gridEvidence = gridControlEvidence(grid, contract.gridContract);
    const violations = [...gridEvidence.failures];
    if (gridEvidence.observedColumns !== columns)
      violations.push({code: "computed-column-count-mismatch"});
    for (const el of sibling.querySelectorAll('button, [role="button"]')) {
      const r = el.getBoundingClientRect();
      const lines = atomicFitRequired(el) ? atomicLabelLines(el) : {measured:true, split:[]};
      if (!lines.measured || lines.split.length) violations.push({code:"sibling-label-integrity",label:el.textContent.trim()});
      if (r.width + 0.5 < contract.gridContract.minTargetWidth)
        violations.push({code:"sibling-undersized-control",label:el.textContent.trim()});
      if (el.scrollWidth > el.clientWidth + 1)
        violations.push({code:"sibling-content-overflow",label:el.textContent.trim()});
    }
    // Catch a constrained sibling whose own contents spill past its allocated
    // track. No claim is made about application-specific semantic readability.
    if (sibling.scrollWidth > sibling.clientWidth + 1)
      violations.push({code:"sibling-region-overflow"});
    if (group.scrollWidth > group.clientWidth + 1)
      violations.push({code:"group-overflow"});
    return {violations, gridEvidence, groupHeight:group.getBoundingClientRect().height,
      siblingWidth:sibling.getBoundingClientRect().width,
      gridWidth:grid.getBoundingClientRect().width,
      rows:Math.ceil(contract.gridContract.controls.length / columns),
      emptyCells:(columns - contract.gridContract.controls.length % columns) % columns};
  }
  function previewAdaptiveGroupCandidate(group, contract, share, columns) {
    const preview = group.cloneNode(true);
    preview.removeAttribute("id");
    preview.setAttribute("aria-hidden", "true");
    preview.setAttribute("inert", "");
    preview.style.setProperty("position", "fixed", "important");
    preview.style.setProperty("left", "-100000px", "important");
    preview.style.setProperty("top", "0px", "important");
    preview.style.setProperty("width", `${group.getBoundingClientRect().width}px`, "important");
    preview.style.setProperty("box-sizing", "border-box", "important");
    preview.style.setProperty("pointer-events", "none", "important");
    const stacked = share === "stack";
    const first = stacked ? null : contract.index === 0 ? share : 1 - share;
    const template = stacked ? "minmax(0, 1fr)" : `${first.toFixed(3)}fr ${(1-first).toFixed(3)}fr`;
    preview.style.setProperty("grid-template-columns", template, "important");
    const grid = preview.children[contract.index];
    grid.style.setProperty("grid-template-columns", `repeat(${columns}, minmax(0, 1fr))`, "important");
    for (const button of grid.children) {
      if (!atomicFitRequired(button)) continue;
      button.style.setProperty("white-space", "nowrap", "important");
      button.style.setProperty("overflow-wrap", "normal", "important");
      button.style.setProperty("word-break", "normal", "important");
    }
    group.parentElement.appendChild(preview);
    try {
      const evidence = candidateGroupEvidence(preview, contract, columns);
      const accepted = evidence.violations.length === 0;
      return {share, columns, template, evidence, accepted,
        // Lower scores are preferable. Layout height and empty rows are
        // explicit objectives, unlike the old first-fit-only algorithm.
        quality: accepted ? {
          rows:evidence.rows, emptyCells:evidence.emptyCells,
          height:evidence.groupHeight, area:evidence.groupHeight * group.getBoundingClientRect().width,
          allocationShift:stacked ? 1 : Math.abs(share - 0.5)
        } : null};
    } finally {preview.remove();}
  }
  function evaluateAdaptiveControlGroup(group) {
    const contract = adaptiveGroupContract(group);
    // Keep the search finite. The ratios are preferences, not requirements;
    // acceptance is always established from real browser measurements.
    const shares = [0.50,0.55,0.60,0.65,0.70,0.75];
    const candidates = [];
    for (const columns of Array.from({length:Math.min(contract.gridContract.maxColumns,
          contract.gridContract.controls.length)},(_,i)=>i+1)) {
      for (const share of [...shares, "stack"])
        candidates.push(previewAdaptiveGroupCandidate(group,contract,share,columns));
    }
    const valid = candidates.filter(candidate=>candidate.accepted);
    valid.sort((a,b)=>a.quality.rows-b.quality.rows ||
      a.quality.height-b.quality.height ||
      a.quality.emptyCells-b.quality.emptyCells ||
      a.quality.allocationShift-b.quality.allocationShift);
    return {schema:GROUP_SCHEMA,status:valid.length?"candidate-verified":"unsatisfied",
      contract:{index:contract.index,gridContract:contract.gridContract},
      candidates, selected:valid[0]||null,
      applicationAuthorized:false,sourceMutationAuthorized:false};
  }
  function applyAdaptiveControlGroup(group, evaluation) {
    if (!group || evaluation?.schema !== GROUP_SCHEMA) fail("adaptive group evaluation required");
    if (!evaluation.selected) return {status:"refused",reason:"no-verified-group-candidate"};
    const contract = adaptiveGroupContract(group);
    const fresh = previewAdaptiveGroupCandidate(group,contract,
      evaluation.selected.share,evaluation.selected.columns);
    if (!fresh.accepted) return {status:"refused",reason:"stale-group-candidate"};
    const grid = contract.grid;
    const before = {parent:group.style.cssText, grid:grid.style.cssText,
      children:[...grid.children].map(x=>x.style.cssText)};
    group.style.setProperty("grid-template-columns",fresh.template,"important");
    const nestedEval = evaluateAdaptiveControlGrid(grid);
    // Selection must honor the previously verified joint arrangement.
    const selectedGrid = nestedEval.candidates.find(c=>c.columns===fresh.columns && c.accepted);
    if (!selectedGrid) {
      group.style.cssText=before.parent;
      return {status:"refused",reason:"joint-candidate-invalid-on-live-group"};
    }
    const applied = applyAdaptiveControlGrid(grid,{...nestedEval,acceptedColumns:fresh.columns});
    const actual = candidateGroupEvidence(group,contract,fresh.columns);
    if (applied.status!=="pass" || actual.violations.length) {
      group.style.cssText=before.parent;
      grid.style.cssText=before.grid;
      [...grid.children].forEach((x,i)=>{x.style.cssText=before.children[i];});
      return {status:"refused",reason:"joint-layout-failed-live-verification",actual,applied};
    }
    if (!adaptiveGroupOriginalStyles.has(group)) adaptiveGroupOriginalStyles.set(group,before.parent);
    group.dataset.mcelLayoutAuthority="mcel-structural-css";
    group.dataset.mcelLayoutProof=grid.dataset.mcelLayoutProof;
    return {status:"pass",columns:fresh.columns,share:fresh.share,
      groupMode:fresh.share === "stack" ? "stacked" : "side-by-side",
      quality:fresh.quality,actual,independentDiagnostics:applied.independentDiagnostics,
      applicationAuthorized:false,sourceMutationAuthorized:false};
  }

  function clearAdaptiveControlGrids(root) {
    adaptiveObservers.get(root)?.disconnect();
    adaptiveObservers.delete(root);
    for (const group of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-group"]')) {
      if (adaptiveGroupOriginalStyles.has(group)) {
        group.style.cssText = adaptiveGroupOriginalStyles.get(group);
        adaptiveGroupOriginalStyles.delete(group);
      }
      delete group.dataset.mcelLayoutAuthority;
      delete group.dataset.mcelLayoutProof;
    }
    for (const element of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-grid"]')) {
      const original = adaptiveOriginalStyles.get(element);
      if (original) {
        element.style.cssText = original.container;
        [...element.children].forEach((button, i) => {if (original.children[i] !== undefined) button.style.cssText = original.children[i];});
        adaptiveOriginalStyles.delete(element);
      }
      delete element.dataset.mcelLayoutProof;
      delete element.dataset.mcelLayoutAuthority;
      delete element.dataset.mcelLayoutColumns;
    }
  }
  function reflowAdaptiveControlGrids(root) {
    const results = [];
    for (const group of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-group"]')) {
      if (group.matches('[data-mcel-canonical-layout-claimed]') || group.closest('[data-mcel-canonical-layout-claimed]')) continue;
      const style = group.ownerDocument.defaultView.getComputedStyle(group);
      if (style.display === "none" || style.visibility === "hidden" || group.getBoundingClientRect().width < 1) continue;
      try {
        const evaluation = evaluateAdaptiveControlGroup(group);
        const applied = applyAdaptiveControlGroup(group,evaluation);
        results.push({controlGrid:String(group.getAttribute("data-mc-widget-id") || ""),
          status:applied.status, columns:applied.columns || null, parentShare:applied.share ?? null,
          groupMode:applied.groupMode || null,
          quality:applied.quality || null, candidates:evaluation.candidates,
          independentDiagnostics:applied.independentDiagnostics || "unavailable",
          reason:applied.reason || null});
      } catch (error) {
        results.push({controlGrid:String(group.getAttribute("data-mc-widget-id") || ""),
          status:"refused",columns:null,candidates:[],reason:String(error?.message || error)});
      }
    }
    for (const element of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-grid"]')) {
      if (element.closest('[data-mcel-canonical-layout-claimed]')) continue;
      if (element.parentElement?.matches?.('[data-mcel-layout-role="adaptive-control-group"]')) continue;
      const style = element.ownerDocument.defaultView.getComputedStyle(element);
      if (style.display === "none" || style.visibility === "hidden" || element.getBoundingClientRect().width < 1) continue;
      try {
        const evaluation = evaluateAdaptiveControlGrid(element);
        const result = applyAdaptiveControlGrid(element, evaluation);
        results.push({controlGrid: String(element.getAttribute("data-mc-widget-id") || ""),
          status: result.status, columns: evaluation.acceptedColumns, candidates: evaluation.candidates,
          independentDiagnostics: result.independentDiagnostics || "unavailable",
          reason: result.reason || null});
      } catch (error) {
        results.push({controlGrid: String(element.getAttribute("data-mc-widget-id") || ""),
          status: "refused", columns: null, candidates: [], reason: String(error?.message || error)});
      }
    }
    root.dataset.mcelNestedLayoutProof = !results.length ? "not-applicable" :
      (results.some(x => x.status !== "pass") ? "fail" :
        results.some(x => x.independentDiagnostics !== "pass") ? "observed-only" : "pass");
    if (typeof CustomEvent === "function" && typeof root.dispatchEvent === "function") {
      root.dispatchEvent(new CustomEvent("mcel:nested-layout-verified", {bubbles: true,
        detail: {schema: ADAPTIVE_SCHEMA, results}}));
    }
    return results;
  }
  function observeAdaptiveControlGrids(root) {
    if (typeof ResizeObserver !== "function" || adaptiveObservers.has(root)) return;
    const observer = new ResizeObserver(() => reflowAdaptiveControlGrids(root));
    for (const group of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-group"]')) observer.observe(group);
    for (const grid of root.querySelectorAll('[data-mcel-layout-role="adaptive-control-grid"]')) {
      if (!grid.parentElement?.matches?.('[data-mcel-layout-role="adaptive-control-group"]')) observer.observe(grid);
    }
    adaptiveObservers.set(root, observer);
  }

  function applyWorkspaceLayout(root, plan, previous = null) {
    if (!root || !plan || plan.schema !== SCHEMA) fail("an inferred layout and host root are required");
    const workspace = root.querySelector(plan.workspaceSelector);
    if (!workspace) fail(`workspace selector did not resolve: ${plan.workspaceSelector}`);
    // Validate the entire projection before touching the DOM. A malformed
    // candidate must leave the last accepted layout unchanged.
    const elements = Object.entries(plan.selectors).map(([id, selector]) => {
      const element = root.querySelector(selector);
      if (!element || element.parentElement !== workspace) fail(`workspace child has no direct host element: ${id}`);
      return [id, element];
    });
    if (previous && previous.selectors) {
      for (const selector of Object.values(previous.selectors)) {
        const node = root.querySelector(selector);
        if (node) node.style.removeProperty("grid-area");
      }
    }
    workspace.style.display = "grid";
    workspace.style.gridTemplateAreas = plan.gridTemplateAreas;
    workspace.style.gridTemplateColumns = plan.gridTemplateColumns;
    workspace.style.gap = `${plan.gap}px`;
    elements.forEach(([id, element]) => { element.style.gridArea = plan.areas[id]; });
    const nestedLayout = reflowAdaptiveControlGrids(root);
    observeAdaptiveControlGrids(root);
    root.dataset.mcelLayoutAuthority = "inferred";
    root.dataset.mcelLayoutMode = plan.mode;
    root.dataset.mcelLayoutRows = String(plan.rows.length);
    if (typeof CustomEvent === "function" && typeof root.dispatchEvent === "function") {
      root.dispatchEvent(new CustomEvent("mcel:layout-inferred", {bubbles: true,
        detail: {schema: plan.schema, mode: plan.mode, rows: plan.rows,
          authority: "semantic-layout", unmetMinWidth: plan.unmetMinWidth, nestedLayout}}));
    }
    return plan;
  }

  function clearWorkspaceLayout(root, plan) {
    if (!root || !plan) return;
    clearAdaptiveControlGrids(root);
    const workspace = root.querySelector(plan.workspaceSelector);
    if (workspace) for (const key of ["display", "grid-template-areas", "grid-template-columns", "gap"]) workspace.style.removeProperty(key);
    for (const selector of Object.values(plan.selectors || {})) {
      const element = root.querySelector(selector);
      if (element) element.style.removeProperty("grid-area");
    }
    delete root.dataset.mcelLayoutAuthority;
    delete root.dataset.mcelLayoutMode;
    delete root.dataset.mcelLayoutRows;
  }


  // Canonical recursive layout-tree execution (mcel.layout-tree.v1). This
  // accepts the normalized DSL/IR declaration, never legacy HTML attributes.
  // A failed hard constraint cannot be converted into a quality score.
  const TREE_SCHEMA = "mcel.layout-tree.v1";
  const TREE_EVIDENCE = "mcel.layout-tree-evaluation.v1";
  const treeOriginalStyles = new WeakMap();
  const treeObservers = new WeakMap();
  function canonicalLayoutTree(source) {
    const tree = source?.schema === TREE_SCHEMA ? source :
      (source?.layoutTree || source?.layouts?.find(layout => layout.layoutTree)?.layoutTree);
    if (!tree || tree.schema !== TREE_SCHEMA || !tree.root) fail("canonical layout-tree.v1 is required");
    const seen = new Set(); let count = 0;
    function validate(node, depth) {
      if (!node || typeof node !== "object" || Array.isArray(node) || depth > 10 || ++count > 64) fail("invalid layout tree depth/size");
      if (Object.keys(node).some(key => !["id","selector","role","children","maxColumns","minTargetWidth","gap","atomicText","variants","verifyControls","requireVisible","auxiliarySelectors","auxiliaryPlacement","keyAttribute"].includes(key)))
        fail("unknown canonical layout property");
      if (typeof node.id !== "string" || !node.id || seen.has(node.id)) fail("duplicate or absent layout node id");
      seen.add(node.id);
      if (typeof node.selector !== "string" || !node.selector.trim()) fail("layout node selector required");
      if (!["group","control-grid","region","repeat"].includes(node.role)) fail("unknown layout node role");
      // A repeated role names one structural template, not one IR node per
      // runtime record. Its key must be an explicit stable DOM identity.
      if (node.role === "repeat") {
        if (typeof node.keyAttribute !== "string" || !/^data-[a-z][a-z0-9-]*$/.test(node.keyAttribute))
          fail("repeat layout role requires a data-* keyAttribute");
      } else if (node.keyAttribute !== undefined) fail("keyAttribute requires repeat layout role");
      if (!Number.isInteger(node.maxColumns ?? 3) || (node.maxColumns ?? 3)<1 || (node.maxColumns ?? 3)>8) fail("invalid layout maxColumns");
      if (!Number.isFinite(node.minTargetWidth ?? 40) || (node.minTargetWidth ?? 40)<24 || (node.minTargetWidth ?? 40)>256) fail("invalid layout minTargetWidth");
      if (!Number.isFinite(node.gap ?? 8) || (node.gap ?? 8)<0 || (node.gap ?? 8)>64) fail("invalid layout gap");
      if (node.atomicText !== undefined && typeof node.atomicText !== "boolean") fail("invalid layout atomicText");
      if (node.requireVisible !== undefined && typeof node.requireVisible !== "boolean") fail("invalid layout requireVisible");
      if (node.verifyControls !== undefined && typeof node.verifyControls !== "boolean") fail("invalid layout verifyControls");
      if (node.auxiliarySelectors !== undefined) {
        const selectors = node.auxiliarySelectors;
        if (node.role !== "group" || !Array.isArray(selectors) ||
            selectors.length < 1 || selectors.length > 8 ||
            selectors.some(selector => typeof selector !== "string" || !selector.trim()) ||
            new Set(selectors).size !== selectors.length)
          fail("invalid layout auxiliarySelectors");
      }
      if (node.auxiliaryPlacement !== undefined &&
          (node.role !== "group" || !node.auxiliarySelectors?.length ||
           node.auxiliaryPlacement !== "flow" ||
           node.variants?.length))
        fail("invalid layout auxiliary placement");
      if (node.variants !== undefined) {
        if (node.role !== "group" || !Array.isArray(node.variants) || node.variants.length < 1 || node.variants.length > 8) fail("invalid layout variants");
        const childIds=new Set((node.children||[]).map(c=>c.id));
        for (const variant of node.variants) {
          if (!variant || Object.keys(variant).sort().join(",") !== "areas,tracks" ||
              !Array.isArray(variant.tracks) || variant.tracks.length < 1 || variant.tracks.length > 8 ||
              variant.tracks.some(track => typeof track !== "string" || !/^(?:[0-9]+(?:\.[0-9]+)?px|minmax\(0,\s*[0-9]+(?:\.[0-9]+)?fr\))$/.test(track)) ||
              !Array.isArray(variant.areas) || variant.areas.length < 1 || variant.areas.length > 12 ||
              variant.areas.some(row => typeof row !== "string")) fail("invalid layout variant CSS");
          const rows=variant.areas.map(row=>row.trim().split(/\s+/));
          if (rows.some(row=>row.length!==variant.tracks.length || row.some(area=>area!=="."&&!childIds.has(area)))) fail("invalid layout area map");
          for (const area of new Set(rows.flat().filter(x=>x!=="."))) {
            const positions=[];
            rows.forEach((row,r)=>row.forEach((v,c)=>{if(v===area) positions.push([r,c]);}));
            const rr=positions.map(p=>p[0]), cc=positions.map(p=>p[1]);
            if (positions.length !== (Math.max(...rr)-Math.min(...rr)+1)*(Math.max(...cc)-Math.min(...cc)+1)) fail("layout area must be rectangular");
          }
        }
      }
      const children = node.children || [];
      if (!Array.isArray(children) || (node.role === "group" ? !children.length : !!children.length)) fail("invalid layout children");
      if (node.role === "group" && node.variants?.length && children.some(child=>child.role === "repeat"))
        fail("layout variants cannot address repeat instances as one CSS grid area");
      for (const child of children) validate(child, depth + 1);
    }
    validate(tree.root, 0);
    return tree;
  }
  function canonicalEntryElements(entry) {
    return entry.els || (entry.el ? [entry.el] : []);
  }
  function resolveLayoutNodes(host, tree) {
    const nodes = [], owned = new Set();
    function walk(definition, parent) {
      if (definition.role === "repeat") {
        if (!parent) fail("repeat layout role requires a parent group");
        let elements;
        try { elements = [...parent.children].filter(child=>child.matches(definition.selector)); }
        catch (_) { fail(`invalid layout selector: ${definition.id}`); }
        const keys = new Set();
        for (const element of elements) {
          const key = element.getAttribute(definition.keyAttribute);
          if (!key || !key.trim() || keys.has(key) || owned.has(element))
            fail(`repeat layout identity is missing, duplicated or aliased: ${definition.id}`);
          keys.add(key);
          owned.add(element);
        }
        nodes.push({def:definition,el:null,els:elements,parent});
        return;
      }
      let element;
      try { element = host.matches(definition.selector) ? host : host.querySelector(definition.selector); }
      catch (_) { fail(`invalid layout selector: ${definition.id}`); }
      if (!element || (parent && element.parentElement !== parent)) fail(`layout structure does not match declaration: ${definition.id}`);
      if (owned.has(element)) fail(`layout selector alias: ${definition.id}`);
      owned.add(element);
      if (definition.role === "control-grid" && (![...element.children].length ||
          ![...element.children].every(eligibleControl))) fail(`control-grid requires direct actionable controls: ${definition.id}`);
      if (definition.auxiliarySelectors) {
        const declaredChildren = (definition.children || []).flatMap(child => {
          try { return [...element.children].filter(node => node.matches(child.selector)); }
          catch (_) { fail(`invalid layout selector: ${child.id}`); }
        });
        const auxiliaries = new Set();
        for (const selector of definition.auxiliarySelectors) {
          let matched;
          try { matched = [...element.children].filter(node => node.matches(selector)); }
          catch (_) { fail(`invalid auxiliary selector: ${definition.id}`); }
          if (matched.length > 1 || (matched.length && (declaredChildren.includes(matched[0]) || auxiliaries.has(matched[0]))))
            fail(`layout auxiliary structure does not match declaration: ${definition.id}`);
          if (matched.length) auxiliaries.add(matched[0]);
        }
      }
      nodes.push({def: definition, el: element});
      for (const child of definition.children || []) walk(child, element);
    }
    walk(tree.root, null);
    if (nodes[0].el !== host) fail("layout tree root must match the supplied host");
    return nodes;
  }
  function canonicalTreeOptions(entry) {
    const def=entry.def;
    if (def.role === "region") return [{columns:0,template:"",gap:0}];
    // All instances share ONE decision, even when their direct children differ.
    // Empty collections are valid; subsequent explicit refresh recomputes this.
    const flowAuxiliaries=def.role === "group" && def.auxiliaryPlacement === "flow" ?
      [...entry.el.children].filter(child=>treeElementVisible(child) &&
        (def.auxiliarySelectors || []).some(selector=>child.matches(selector))).length : 0;
    const count = def.role === "group" ? def.children.length + flowAuxiliaries :
      (def.role === "repeat" ? entry.els.reduce((maximum,el)=>Math.max(maximum,el.children.length),0) : entry.el.children.length);
    if (def.role === "repeat" && count === 0) return [{columns:0,template:"",gap:0}];
    const options = [];
    if (def.variants?.length) return def.variants.map(variant=>({
      columns:variant.tracks.length,template:variant.tracks.join(" "),gap:def.gap ?? 8,
      areas:variant.areas.slice(), names:[...new Set(variant.areas.join(" ").split(/\s+/).filter(x=>x!=="."))]
    }));
    for (let columns=1; columns<=Math.min(def.maxColumns || 3,count);columns++) {
      options.push({columns,template:`repeat(${columns}, minmax(0, 1fr))`,gap:def.gap ?? 8});
      // A generic two-region grouping may redistribute space, not just change
      // column count. These are bounded candidate ratios, never source CSS.
      if (def.role === "group" && count === 2 && columns === 2)
        for (const split of [0.35,0.4,0.45,0.55,0.6,0.65])
          options.push({columns,template:`minmax(0, ${split}fr) minmax(0, ${1-split}fr)`,gap:def.gap ?? 8});
    }
    return options;
  }
  function setCanonicalTreeStyles(entries, choices) {
    entries.forEach((entry,index) => {
      const choice = choices[index];
      if (!choice.columns) return;
      for (const el of canonicalEntryElements(entry)) {
        // Never turn a host-hidden application pane back on with generated !important display.
        if (!treeElementVisible(el)) continue;
        el.style.setProperty("display","grid","important");
        el.style.setProperty("grid-template-columns",choice.template,"important");
        el.style.setProperty("gap",`${choice.gap}px`,"important");
        if (choice.areas) {
          el.style.setProperty("grid-template-areas",choice.areas.map(row=>`"${row}"`).join(" "),"important");
          for (const child of entry.def.children || []) {
            const target=[...el.children].find(node=>node.matches(child.selector));
            if (target && choice.names.includes(child.id)) target.style.setProperty("grid-area",child.id,"important");
          }
        }
        if (entry.def.role === "control-grid" && entry.def.atomicText !== false) {
          for (const button of el.children) {
            if (!atomicFitRequired(button)) continue;
            button.style.setProperty("white-space","nowrap","important");
            button.style.setProperty("overflow-wrap","normal","important");
            button.style.setProperty("word-break","normal","important");
          }
        }
      }
    });
  }
  function treeElementVisible(el) {
    for (let node=el; node; node=node.parentElement) {
      const style=node.ownerDocument.defaultView.getComputedStyle(node);
      if (node.hidden || style.display === "none" || style.visibility === "hidden") return false;
    }
    return el.getBoundingClientRect().width > 0;
  }
  function canonicalTreeEvidence(entries, choices) {
    const failures = [], records=[];
    let emptyCells=0, gridRows=0, minControlSlack=null;
    const trackControlSlack=(width,minimum)=>{
      const slack=width-minimum;
      if(Number.isFinite(slack))minControlSlack=minControlSlack===null?slack:Math.min(minControlSlack,slack);
    };
    entries.forEach((entry,index) => {
      const {def}=entry, choice=choices[index];
      const instances=canonicalEntryElements(entry);
      if (def.role === "repeat" && !instances.length) {
        records.push({id:def.id,role:"repeat",instances:0,columns:0});
      }
      for (const el of instances) {
      const recordId=def.role === "repeat" ? `${def.id}[${el.getAttribute(def.keyAttribute)}]` : def.id;
      const style=el.ownerDocument.defaultView.getComputedStyle(el);
      const rect=el.getBoundingClientRect();
      if (!treeElementVisible(el)) {
        records.push({id:recordId,role:def.role,visible:false,columns:choice.columns});
        continue;
      }
      if (choice.areas) {
        const listed=new Set(choice.names);
        for (const child of def.children) {
          const target=entries.find(entry=>entry.def===child)?.el;
          if (target && treeElementVisible(target) !== listed.has(child.id))
            failures.push({id:def.id,code:"layout-variant-visibility-mismatch",child:child.id});
        }
        for (const child of el.children) {
          if (!treeElementVisible(child) || def.children.some(c=>child.matches(c.selector))) continue;
          const auxiliary = (def.auxiliarySelectors || []).some(selector => child.matches(selector));
          if (!auxiliary) {
            failures.push({id:def.id,code:"undeclared-visible-layout-region"});
            continue;
          }
          const controlStyle = child.ownerDocument.defaultView.getComputedStyle(child);
          if (!["absolute", "fixed"].includes(controlStyle.position))
            failures.push({id:def.id,code:"auxiliary-control-in-layout-flow"});
        }
      }
      // In-flow auxiliary controls are explicitly declared optional members
      // of the group. They retain DOM order and receive a grid cell; reject
      // absolute positioning and any collision with declared regions.
      if (def.role === "group" && def.auxiliaryPlacement === "flow") {
        const visibleChildren=[...el.children].filter(treeElementVisible);
        for (const child of visibleChildren) if (!def.children.some(c=>child.matches(c.selector)) &&
            !(def.auxiliarySelectors||[]).some(selector=>child.matches(selector)))
          failures.push({id:def.id,code:"undeclared-visible-layout-region"});
        const participants=visibleChildren.filter(child=>
          (def.children.some(c=>child.matches(c.selector)) ||
           (def.auxiliarySelectors||[]).some(selector=>child.matches(selector))));
        for (const auxiliary of participants.filter(child=>
          (def.auxiliarySelectors||[]).some(selector=>child.matches(selector)))) {
          const controlStyle=auxiliary.ownerDocument.defaultView.getComputedStyle(auxiliary);
          if (["absolute","fixed"].includes(controlStyle.position))
            failures.push({id:def.id,code:"declared-flow-auxiliary-out-of-flow"});
          const box=auxiliary.getBoundingClientRect();
          if (box.width < 40 || box.height < 24)
            failures.push({id:def.id,code:"flow-auxiliary-target-undersized"});
        }
        for (let i=0;i<participants.length;i++) for (let j=i+1;j<participants.length;j++) {
          const a=participants[i].getBoundingClientRect(),b=participants[j].getBoundingClientRect();
          if (Math.min(a.right,b.right)-Math.max(a.left,b.left)>1 &&
              Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)
            failures.push({id:def.id,code:"declared-flow-region-overlap"});
        }
      }
      const children=["control-grid","repeat"].includes(def.role) ? [...el.children] : (def.role === "group" ?
        [...el.children].filter(child => def.auxiliaryPlacement === "flow" ||
          !(def.auxiliarySelectors || []).some(selector => child.matches(selector))) : []);
      if (choice.columns && gridTrackCount(style.gridTemplateColumns)!==choice.columns)
        failures.push({id:def.id,code:"computed-css-track-conflict"});
      if (el.scrollWidth > el.clientWidth + 1 && !["auto","scroll"].includes(style.overflowX))
        failures.push({id:def.id,code:"region-content-overflow"});
      if (choice.columns) {
        gridRows += Math.ceil(children.length / choice.columns);
        emptyCells += (choice.columns - children.length % choice.columns) % choice.columns;
      }
      // Region siblings are part of the same hard-constraint decision. An
      // excellent keypad layout is still invalid if the adjacent toolbar
      // becomes unreadable or unusable.
      if (["region","repeat"].includes(def.role) && def.verifyControls !== false) for (const button of el.querySelectorAll('button, [role="button"]')) {
        // A verified, negotiated collection has its own registered presentation
        // authority. Its dynamic slot must not be reinterpreted as an ordinary
        // region-level control (including a row whose accessible name now
        // contains the disclosed record). Non-negotiated controls still gate.
        const negotiated=!!el.closest('.mcel-universal-composition--negotiated');
        if (negotiated && button.closest('[data-mcel-presentation-slot="collection-unclip-extension"]'))continue;
        if (negotiated && button.closest('mcel-row[data-mcel-element-id="element.core.collection-row"]')?.
            querySelector(':scope > [data-mcel-presentation-slot="inline-detail"], :scope > [data-mcel-presentation-slot="unclip-extension"]'))continue;
        if (!treeElementVisible(button)) continue;
        const r=button.getBoundingClientRect();
        trackControlSlack(r.width,def.minTargetWidth ?? 40);
        if (r.width + .5 < (def.minTargetWidth ?? 40))
          failures.push({id:def.id,code:"sibling-undersized-target",label:button.textContent.trim(),width:r.width});
        if (button.scrollWidth > button.clientWidth + 1)
          failures.push({id:def.id,code:"sibling-content-overflow",label:button.textContent.trim()});
        if (def.atomicText !== false && atomicFitRequired(button)) {
          const text=atomicLabelLines(button);
          if (!text.measured || text.split.length)
            failures.push({id:def.id,code:"sibling-text-integrity",label:button.textContent.trim()});
        }
      }
      if (def.role === "control-grid") for (const button of children) {
        if (!treeElementVisible(button)) continue;
        const r=button.getBoundingClientRect();
        trackControlSlack(r.width,def.minTargetWidth ?? 40);
        if (r.width + .5 < (def.minTargetWidth ?? 40)) failures.push({id:def.id,code:"undersized-target",label:button.textContent.trim(),width:r.width});
        if (button.scrollWidth > button.clientWidth + 1) failures.push({id:def.id,code:"control-content-overflow",label:button.textContent.trim()});
        if (def.atomicText !== false && atomicFitRequired(button)) {
          const text=atomicLabelLines(button);
          if (!text.measured) failures.push({id:def.id,code:"text-measurement-unavailable"});
          if (text.split.length) failures.push({id:def.id,code:"atomic-label-split",label:button.textContent.trim(),split:text.split});
        }
      }
      records.push({id:recordId,templateId:def.id,role:def.role,columns:choice.columns,width:rect.width,height:rect.height,
        computedColumns:style.gridTemplateColumns});
      }
    });
    return {failures,records,quality:{height:entries[0].el.getBoundingClientRect().height,
      emptyCells,gridRows,minControlSlackPx:minControlSlack}};
  }
  // Snapshot the exact nodes rather than child indices. A notebook can insert,
  // remove, reorder or replace records between canonical-tree refreshes.
  function canonicalTreeStyleSnapshot(entries) {
    const elements=new Set();
    for (const entry of entries) for (const el of canonicalEntryElements(entry)) {
      elements.add(el);
      if (["group","control-grid"].includes(entry.def.role))
        for (const child of el.children) elements.add(child);
    }
    return [...elements].map(el=>({el,hadStyle:el.hasAttribute("style"),css:el.getAttribute("style") || ""}));
  }
  function restoreCanonicalTreeStyles(records) {
    for (const record of records) {
      if (record.hadStyle) record.el.style.cssText=record.css;
      else { record.el.setAttribute("style", ""); record.el.removeAttribute("style"); }
    }
    // Chromium can reintroduce an empty inline style attribute during a
    // layout flush. Run one final idempotent cleanup of originally absent attrs.
    for (const record of records) if (!record.hadStyle) {
      record.el.setAttribute("style", "");record.el.removeAttribute("style");
    }
  }
  function prepareCanonicalTreePreview(host, tree) {
    if (!host.parentElement) fail("layout host must be attached");
    const preview=host.cloneNode(true);
    // Layout candidates must never attach cloned browsing contexts. Keep the
    // iframe's host-visible box, but do not instantiate an active document.
    for (const frame of preview.querySelectorAll("iframe")) {
      const placeholder=frame.ownerDocument.createElement("div");
      for (const attr of ["id","class","style"]) {
        if (frame.hasAttribute(attr)) placeholder.setAttribute(attr,frame.getAttribute(attr));
      }
      placeholder.setAttribute("data-mcel-inert-frame","true");
      // An iframe is a replaced inline element (default 300x150). A div is
      // not: give the inert substitute equivalent default box dimensions.
      placeholder.style.setProperty("display","inline-block");
      placeholder.style.setProperty("vertical-align","baseline");
      const width=frame.getAttribute("width");
      const height=frame.getAttribute("height");
      placeholder.style.setProperty("width",width && /^\d+(?:\.\d+)?(?:px|%)?$/i.test(width.trim())
        ? (/^\d+(?:\.\d+)?$/.test(width.trim()) ? `${width.trim()}px` : width.trim()) : "300px");
      placeholder.style.setProperty("height",height && /^\d+(?:\.\d+)?(?:px|%)?$/i.test(height.trim())
        ? (/^\d+(?:\.\d+)?$/.test(height.trim()) ? `${height.trim()}px` : height.trim()) : "150px");
      // Inline iframe sizing takes precedence over HTML width/height attrs.
      for (const prop of ["width","height","display","vertical-align"]) {
        const authored=frame.style.getPropertyValue(prop);
        if (authored) placeholder.style.setProperty(prop,authored,frame.style.getPropertyPriority(prop));
      }
      frame.replaceWith(placeholder);
    }
    // Preserve ID selectors inside the isolated clone; host-local resolution
    // never queries through document.getElementById().
    preview.setAttribute("inert",""); preview.setAttribute("aria-hidden","true");
    preview.setAttribute("data-mcel-layout-preview","true");
    preview.style.setProperty("position","fixed","important");
    preview.style.setProperty("left","-100000px","important");
    preview.style.setProperty("top","0px","important");
    preview.style.setProperty("width",`${host.getBoundingClientRect().width}px`,"important");
    preview.style.setProperty("box-sizing","border-box","important");
    preview.style.setProperty("pointer-events","none","important");
    host.parentElement.appendChild(preview);
    try {
      const entries=resolveLayoutNodes(preview,tree);
      // Only candidate-owned styles are reset between measurements; these are
      // the nodes setCanonicalTreeStyles can write (including direct controls).
      const originalStyles=canonicalTreeStyleSnapshot(entries).map(record=>({el:record.el,
        css:record.hadStyle ? record.css : null}));
      return {preview,entries,originalStyles};
    } catch (error) {
      preview.remove();
      throw error;
    }
  }
  function measureCanonicalTreePreview(context, choices) {
    // Each candidate must start from the identical authored clone. This also
    // clears grid areas and atomic-label styling left by previous variants.
    for (const {el,css} of context.originalStyles) {
      if (css === null) el.removeAttribute("style");
      else el.setAttribute("style",css);
    }
    const {preview,entries}=context;
    setCanonicalTreeStyles(entries,choices);
    const evidence=canonicalTreeEvidence(entries,choices);
    // Keep the independent atomic-label gate for every candidate, not merely
    // for the selected candidate.
    if (!evidence.failures.length) {
      const detector=global.McelSelfDiagnosis?._private?.detectAtomicControlLabelSplits;
      if (typeof detector === "function") {
        try {
          const findings=detector(preview,{});
          evidence.independent="pass";
          if (findings.length) {
            evidence.independent="fail";
            evidence.failures.push(...findings.map(f=>({id:f.controlId||"surface",code:"independent-atomic-text-split",label:f.label})));
          }
        } catch (_) { evidence.independent="unavailable"; }
      } else evidence.independent="unavailable";
    }
    return evidence;
  }
  function previewCanonicalTree(host, tree, choices) {
    // A fresh preview still independently verifies the winner before the real
    // application DOM is modified by applyCanonicalLayoutTree.
    const context=prepareCanonicalTreePreview(host,tree);
    try {return measureCanonicalTreePreview(context,choices);}
    finally {context.preview.remove();}
  }
  // Patch 14.0: decisions are discrete; measurements never participate in
  // their identity. This projection is observational and does not replace
  // incumbent layout selection or the canonical tree schema.
  function separateCanonicalTreeLayout(tree, selected) {
    if (!selected) return null;
    const regions=[];
    function walk(node, index) {
      const choice=selected.choices[index.value++];
      regions.push({id:node.id,role:node.role,columns:choice.columns,
        template:choice.template,gap:choice.gap,areas:choice.areas||null});
      for (const child of node.children||[]) walk(child,index);
    }
    walk(tree.root,{value:0});
    return {
      decision:{schema:"mcel.layout-decision.v1",name:"mcel.layout.tree/"+encodeURIComponent(tree.root.id),
        family:"canonical-tree",mode:"declared",fields:[],regions,ordering:"explicit",configuration:null},
      metrics:{schema:"mcel.layout-measurements.v1",quality:{...selected.evidence.quality},
        failures:selected.evidence.failures.map(x=>({...x})),
        records:selected.evidence.records.map(x=>({...x}))}
    };
  }
  function evaluateCanonicalLayoutTree(host, source, options={}) {
    const tree=canonicalLayoutTree(source);
    const entries=resolveLayoutNodes(host,tree);
    const optionsByEntry=entries.map(canonicalTreeOptions);
    const maxCandidates=Number(options.maxCandidates || 192);
    if (!Number.isInteger(maxCandidates) || maxCandidates < 1 || maxCandidates > 512) fail("invalid candidate limit");
    const totalCombinations=optionsByEntry.reduce((total,list)=>
      Math.min(maxCandidates+1,total * list.length),1);
    const authoredCss=entries.filter(entry=>entry.def.role!=="region").map(entry=>{
      const targets=canonicalEntryElements(entry),el=targets[0];
      return {id:entry.def.id,selector:entry.def.selector,instanceCount:targets.length,
        instanceKeys:entry.def.role==="repeat" ? targets.map(item=>item.getAttribute(entry.def.keyAttribute)) : undefined,
        computedGridTracks:el?.ownerDocument.defaultView.getComputedStyle(el).gridTemplateColumns || null,
        inlineGridDeclaration:el?.style.getPropertyValue("grid-template-columns") || "",
        inlineGridPriority:el?.style.getPropertyPriority("grid-template-columns") || ""};
    });
    const candidates=[];
    const context=prepareCanonicalTreePreview(host,tree);
    try {
      function search(choices,index) {
        if (index===optionsByEntry.length) {
          const evidence=measureCanonicalTreePreview(context,choices);
          candidates.push({choices:choices.map(choice=>({...choice})),accepted:!evidence.failures.length,evidence});
          return;
        }
        for (const choice of optionsByEntry[index]) {
          if (candidates.length >= maxCandidates) return;
          search([...choices,choice],index+1);
        }
      }
      search([],0);
      // A bounded search must never drop the incumbent by truncation. The
      // previous state can only nominate a choice from the CURRENT tree's
      // allowed options, and it receives the same independent browser gates.
      if (options.continuity === "lab" && options.incumbentChoices !== undefined) {
        const prior=options.incumbentChoices;
        const equalChoice=(a,b)=>global.McelLayoutContinuity.canonical(a)===
          global.McelLayoutContinuity.canonical(b);
        if (!Array.isArray(prior) || prior.length!==optionsByEntry.length ||
            prior.some((choice,i)=>!optionsByEntry[i].some(allowed=>equalChoice(choice,allowed))))
          fail("committed tree choices do not match current canonical options");
        if (!candidates.some(candidate=>equalChoice(candidate.choices,prior))) {
          const evidence=measureCanonicalTreePreview(context,prior);
          candidates.push({choices:prior.map(choice=>({...choice})),
            accepted:!evidence.failures.length,evidence,incumbentMeasured:true});
        }
      }
    } finally { context.preview.remove(); }
    const acceptable=candidates.filter(candidate=>candidate.accepted);
    acceptable.sort((a,b)=>a.evidence.quality.height-b.evidence.quality.height ||
      a.evidence.quality.emptyCells-b.evidence.quality.emptyCells ||
      a.evidence.quality.gridRows-b.evidence.quality.gridRows ||
      (JSON.stringify(a.choices)<JSON.stringify(b.choices)?-1:(JSON.stringify(a.choices)>JSON.stringify(b.choices)?1:0)));
    const selected=acceptable[0] || null;
    const separated=separateCanonicalTreeLayout(tree,selected);
    return {schema:TREE_EVIDENCE,status:selected?"candidate-verified":"unsatisfied",
      tree, candidates,selected,decision:separated?.decision||null,
      metrics:separated?.metrics||null,searchTruncated:totalCombinations>maxCandidates,
      authoredCss, generatedCss:selected?entries.filter(entry=>entry.def.role!=="region").map(entry=>({
        id:entry.def.id,selector:entry.def.selector,
        instanceCount:canonicalEntryElements(entry).length,
        instanceKeys:entry.def.role==="repeat" ? entry.els.map(el=>el.getAttribute(entry.def.keyAttribute)) : undefined,
        gridTemplateColumns:selected.choices[entries.indexOf(entry)].template,
        display:"grid",gapPx:selected.choices[entries.indexOf(entry)].gap,
        ownedProperties:["display","grid-template-columns","gap"]
      })):[],
      applicationAuthorized:false,sourceMutationAuthorized:false};
  }
  function applyCanonicalLayoutTree(host,evaluation) {
    if (!host || evaluation?.schema !== TREE_EVIDENCE || !evaluation.selected) return {status:"refused",reason:"no-verified-layout-candidate"};
    let entries;
    try { entries=resolveLayoutNodes(host,canonicalLayoutTree(evaluation.tree)); }
    catch (error) { return {status:"refused",reason:String(error)}; }
    const before=canonicalTreeStyleSnapshot(entries);
    const fresh=previewCanonicalTree(host,evaluation.tree,evaluation.selected.choices);
    if (fresh.failures.length) return {status:"refused",reason:"stale-layout-candidate",evidence:fresh};
    setCanonicalTreeStyles(entries,evaluation.selected.choices);
    const observed=canonicalTreeEvidence(entries,evaluation.selected.choices);
    const detector=global.McelSelfDiagnosis?._private?.detectAtomicControlLabelSplits;
    let independent="unavailable";
    let independentFindings=[];
    if (typeof detector === "function") {
      try { independentFindings=detector(host,{}); independent=independentFindings.length===0 ? "pass" : "fail"; }
      catch (_) { independent="fail"; }
    }
    if (observed.failures.length || independent === "fail") {
      restoreCanonicalTreeStyles(before);
      return {status:"refused",reason:"live-layout-verification-failed",observed,independent,
        independentFindings: independentFindings.map(f=>({controlId:f.controlId,label:f.label,type:f.type}))};
    }
    if (!treeOriginalStyles.has(host)) treeOriginalStyles.set(host,before);
    else {
      const original=treeOriginalStyles.get(host);
      const seen=new Set(original.map(record=>record.el));
      for (const record of before) if (!seen.has(record.el)) {original.push(record);seen.add(record.el);}
    }
    host.dataset.mcelCanonicalLayoutProof=independent==="pass"?"pass":"observed-only";
    host.dataset.mcelCanonicalLayoutAuthority="mcel-layout-tree.v1";
    return {status:"pass",observed,independent,quality:evaluation.selected.evidence.quality,
      applicationAuthorized:false,sourceMutationAuthorized:false};
  }
  function clearCanonicalLayoutTree(host) {
    const original=treeOriginalStyles.get(host);
    if (original) {
      restoreCanonicalTreeStyles(original);
      treeOriginalStyles.delete(host);
    }
    delete host.dataset.mcelCanonicalLayoutProof;
    delete host.dataset.mcelCanonicalLayoutAuthority;
    if (original) restoreCanonicalTreeStyles(original);
  }

  function mountCanonicalLayoutTree(host, normalizedIr, options={}) {
    if (!host || treeObservers.has(host)) fail("canonical layout host is already mounted");
    const tree=canonicalLayoutTree(normalizedIr);
    const active=options.continuity === "lab";
    if (active && !global.McelLayoutContinuity?.planTree)
      fail("explicit tree continuity lab requires mcel-layout-continuity.js");
    if (options.continuity !== undefined && options.continuity !== "off" && !active)
      fail("unknown canonical-tree continuity policy");
    const continuity=active?global.McelLayoutContinuity:null;
    let committed=active && options.previousState ? JSON.parse(JSON.stringify(options.previousState)) : null;
    if(active && committed && (committed.schema!==continuity.TREE_STATE_SCHEMA ||
        committed.policy!==continuity.TREE_POLICY))fail("incompatible restored canonical-tree state");
    let last=null,closed=false,pending=false;
    const refuse=(reason,extra={})=>{
      // A rejected refresh cannot leave an earlier acceptance token current.
      // The last committed geometry remains untouched for safe recovery.
      if (last?.status === "pass") {
        delete host.dataset.mcelCanonicalLayoutAuthority;
        host.dataset.mcelCanonicalLayoutProof="fail";
      }
      return last={status:"refused",reason,...extra};
    };
    const run=()=>{
      let evaluation;
      try {
        const sameTree=committed && committed.signature===continuity.canonical(tree);
        evaluation=evaluateCanonicalLayoutTree(host,tree,{...options,
          incumbentChoices:active && sameTree?committed.choices:undefined});
        let planned=null;
        if(active) {
          planned=continuity.planTree({tree,evaluation,previous:committed,policy:options.continuityPolicy||{}});
          if(planned.status!=="selected")return refuse(planned.record.reason,
            {continuity:planned.record,evaluation});
          const selected=planned.candidate;
          const separated=separateCanonicalTreeLayout(tree,selected);
          evaluation={...evaluation,selected,decision:separated.decision,metrics:separated.metrics,
            generatedCss:evaluation.generatedCss.map(entry=>{
              const region=separated.decision.regions.find(region=>region.id===entry.id);
              return {...entry,gridTemplateColumns:region.template,gapPx:region.gap};
            })};
        }
        const applied=applyCanonicalLayoutTree(host,evaluation);
        if(applied.status!=="pass")return refuse(applied.reason||"layout-application-refused",
          {evaluation,continuity:planned?.record||null});
        if(active)committed=planned.state;
        return last={...applied,evaluation,continuity:planned?.record||null};
      } catch(error) {return refuse(String(error),{evaluation:evaluation||null});}
    };
    const initial=run();
    if(initial.status!=="pass")return {status:"refused",reason:initial.reason||"unsatisfied",initial};
    let lastWidth=host.getBoundingClientRect().width;
    const observers=[];
    const schedule=()=>{
      if(closed||pending)return;
      pending=true;
      const view=host.ownerDocument.defaultView;
      const frame=view?.requestAnimationFrame || (fn=>fn());
      frame.call(view,()=>{pending=false;if(!closed)run();});
    };
    if(options.observeResize!==false && typeof ResizeObserver==="function") {
      const observer=new ResizeObserver(()=>{
        const width=host.getBoundingClientRect().width;
        if(Math.abs(width-lastWidth)<1)return;
        lastWidth=width;
        if(active)schedule();
        else try{run();}catch(_){host.dataset.mcelCanonicalLayoutProof="fail";}
      });observer.observe(host);observers.push(observer);
    }
    if(active && options.observeMutations!==false && typeof MutationObserver==="function") {
      const observer=new MutationObserver(schedule);
      observer.observe(host,{subtree:true,childList:true,characterData:true});
      observers.push(observer);
    }
    treeObservers.set(host,{observers});
    return {status:"pass",initial,observation:observers.length?"active":"external",
      refresh:run,getLastDecision:()=>last?.continuity||null,
      getCommittedState:()=>committed?JSON.parse(JSON.stringify(committed)):null,
      unmount:()=>unmountCanonicalLayoutTree(host)};
  }
  function unmountCanonicalLayoutTree(host) {
    const record=treeObservers.get(host);
    if(record)for(const observer of record.observers||[])observer.disconnect();
    treeObservers.delete(host);
    clearCanonicalLayoutTree(host);
  }

  // Semantic collection representation contract. This is the SAME shared
  // layout authority exported to MCEL hosts for canonical layout trees.
  // Collection layout is opt-in: a registered collection renderer supplies a
  // semantic projection; the host never guesses priorities from CSS classes.
  const COLLECTION_LINK_SCHEMA = "mcel.representation-layout-link.experiment.v1";
  const COLLECTION_EVIDENCE_SCHEMA = "mcel.semantic-collection-layout-evaluation.v1";
  const collectionLayouts = new WeakMap();
  function resolveSemanticCollection(host, contract, registry) {
    const link=contract?.layout_link;
    if (!host || !contract || link?.schema !== COLLECTION_LINK_SCHEMA ||
        !registry || typeof registry.get!=="function") fail("registered semantic collection contract is required");
    const columns=contract.field_contracts;
    const keys=columns?.map(column=>column.key);
    if (!Array.isArray(columns) || !columns.length || columns.length>16 ||
        keys.some(key=>typeof key!=="string" || !/^[a-zA-Z][\w-]*$/.test(key)) ||
        new Set(keys).size!==keys.length ||
        columns.some(col=>typeof col.label!=="string" || typeof col.required!=="boolean"))
      fail("invalid semantic collection fields");
    if (!Array.isArray(link.required_keys) || !Array.isArray(link.identifier_keys) ||
        link.required_keys.some(key=>!keys.includes(key)) ||
        link.identifier_keys.some(key=>!keys.includes(key)) ||
        !Number.isFinite(link.compact_breakpoint_px) || link.compact_breakpoint_px<200 ||
        !Number.isFinite(link.min_visible_cell_px) || link.min_visible_cell_px<24 ||
        !Array.isArray(contract.source_rows) ||
        !Array.isArray(contract.projection?.rows) || contract.projection.collisions?.length)
      fail("invalid semantic collection obligations");
    const registered=(id,tag)=>registry.get(id)?.renderer?.htmlTag===tag;
    if (!registered("element.core.collection","mcel-collection") ||
        !registered("element.core.collection-row","mcel-row") ||
        !registered("element.core.field","mcel-field")) fail("unregistered collection component");
    const collection=host.querySelector("mcel-collection");
    if (!collection || collection.dataset.mcelElementId!=="element.core.collection" ||
        host.querySelectorAll("mcel-collection").length!==1) fail("collection host not registered");
    const anchors=[...collection.children].filter(child=>child.dataset.mcelPopoverAnchor==='true');
    // Anchors carry no semantic fields and exist solely to reserve the current
    // row's list geometry during its top-layer promotion. Require exact pairing.
    if(anchors.some(a=>a.localName!=='div'||a.children.length||
       !collection.querySelector(':scope > mcel-row.mcel-source-toplayer[data-row-id="'+CSS.escape(a.dataset.rowId||'')+'"]')))
      fail('unpaired popover geometry anchor');
    // The scrolling element itself can own a single append-only presentation
    // extension. It is real DOM content but never an authoritative source row.
    const collectionExtensions=[...collection.children].filter(child=>
      child.dataset.mcelPresentationSlot==='collection-unclip-extension');
    if(collectionExtensions.length>1 || collectionExtensions.some(child=>
      child.localName!=='section'||!collection.classList.contains('mcel-collection-unclipped') ||
      !host.classList.contains('mcel-semantic-collection--negotiated') ||
      !(child.matches('.mcel-semantic-collection__detail-content') ||
        child.querySelector('.mcel-semantic-collection__detail-content'))))
      fail('unauthorized collection unclipping extension');
    const rows=[...collection.children].filter(child=>child.dataset.mcelPopoverAnchor!=='true' &&
      child.dataset.mcelPresentationSlot!=='collection-unclip-extension');
    const source=new Map(contract.source_rows.map(row=>[String(row.id),row]));
    const projection=new Map(contract.projection.rows.map(row=>[String(row.id),row]));
    const knownIds=new Set(source.keys());
    if (knownIds.size!==contract.source_rows.length ||
        projection.size!==contract.projection.rows.length ||
        [...knownIds].some(id=>!projection.has(id))) fail("duplicate or unmatched source identities");
    const visibleIds=new Set();
    // Presentation is not permitted to erase the distinction between
    // different authoritative identifiers, even for an unfriendly caller.
    for (const key of link.identifier_keys) {
      const seen=new Map();
      for (const [id,row] of source) {
        if (!Object.prototype.hasOwnProperty.call(row,key)) continue;
        const raw=String(row[key]);
        const displayed=String(projection.get(id)?.cells?.[key]?.display);
        if (seen.has(displayed) && seen.get(displayed)!==raw)
          fail("semantic identity collision: "+key);
        seen.set(displayed,raw);
      }
    }
    for (const row of rows) {
      if (row.localName!=="mcel-row" || row.dataset.mcelElementId!=="element.core.collection-row" ||
          !knownIds.has(row.dataset.rowId)) fail("unregistered or unknown collection row");
      if (visibleIds.has(row.dataset.rowId)) fail("duplicate rendered row identity");
      visibleIds.add(row.dataset.rowId);
      // Negotiated dynamic presentations are explicitly declared auxiliary slots,
      // never semantic fields. Reject arbitrary children, duplicate slots and
      // slots whose owning row identity does not match the source record.
      const children=[...row.children];
      const slots=children.filter(child=>child.dataset.mcelPresentationSlot!==undefined);
      const slotsAuthorized=host.classList.contains('mcel-semantic-collection--negotiated') &&
        slots.length<=2 && new Set(slots.map(slot=>slot.dataset.mcelPresentationSlot)).size===slots.length &&
        slots.every(slot=>slot.localName==='section' &&
          slot.dataset.sourceRowId===row.dataset.rowId && (
            (slot.classList.contains('mcel-semantic-collection__inline-detail') &&
              slot.dataset.mcelPresentationSlot==='inline-detail' &&
              slot.dataset.presentation==='inline-expand' &&
              !!slot.querySelector(':scope > .mcel-semantic-collection__detail-content')) ||
            // A positioned descendant of the *real row*. It is not an extra
            // semantic record, and must contain only the negotiated extension.
            (slot.classList.contains('mcel-unclip-card') &&
              slot.dataset.mcelPresentationSlot==='unclip-extension' &&
              slot.dataset.presentation==='unclip-preserve-geometry' &&
              !!slot.querySelector(':scope > .mcel-unclip-extension-frame > .mcel-unclip-extension-viewport > .mcel-semantic-collection__detail-content'))));
      if(slots.length && !slotsAuthorized)fail('unauthorized collection presentation slot');
      const fields=children.filter(child=>!slots.includes(child));
      if (fields.length!==columns.length || children.length!==fields.length+slots.length ||
          fields.some((field,i)=>
          field.localName!=="mcel-field" || field.dataset.mcelElementId!=="element.core.field" ||
          field.dataset.semanticField!==keys[i] || field.dataset.sourceRowId!==row.dataset.rowId ||
          !field.querySelector(".field-value") || !field.querySelector(".field-label")))
        fail("collection rows do not match declared semantic fields");
      for (const field of fields) {
        const key=field.dataset.semanticField;
        const original=source.get(row.dataset.rowId);
        const projected=projection.get(row.dataset.rowId)?.cells?.[key];
        const missing=!Object.prototype.hasOwnProperty.call(original,key);
        const empty=!missing && original[key]==="";
        const expected=missing?"Not provided":empty?"Empty":String(projected?.display);
        const display=field.querySelector(".field-value");
        const current=display?.textContent;
        // A negotiated row may temporarily retain precisely the text the user
        // is selecting. The live canonical value remains in the projection and
        // the pending target is verified; selection MUST overlap the retained
        // text and the retained DOM must match the recorded previous value.
        // No bare flag can authorize showing arbitrary stale semantic values.
        let selectedRetention=false;
        if (current!==expected && host.classList.contains('mcel-semantic-collection--negotiated') &&
            field.dataset.updatePending==='true' && display?.dataset.updatePending==='true' &&
            display.dataset.retainedText===current && display.dataset.pendingCurrent===expected){
          const selection=host.ownerDocument.getSelection?.();
          if(selection && !selection.isCollapsed && display.isConnected){
            for(let n=0;n<selection.rangeCount;n++){
              try{if(selection.getRangeAt(n).intersectsNode(display))selectedRetention=true;}
              catch(_ignored){}
            }
          }
        }
        if (!projected || field.dataset.full!==String(missing?"":original[key]) ||
            field.dataset.sourceMissing!==String(missing) ||
            field.dataset.sourceEmpty!==String(empty) ||
            (current!==expected && !selectedRetention))
          fail("rendered collection does not preserve semantic source");
      }
    }
    return {columns,keys,link,collection,rows};
  }
  // Stable decisions and volatile geometry are exposed separately. Field
  // source keys are explicitly marked nonportable until a canonical semantic
  // property reference is registered; they are never silently promoted to
  // persistent semantic identities. Existing consumers continue using plan.
  function separateSemanticCollectionLayout(evaluation,contract) {
    if (evaluation?.status!=="candidate-verified" || !evaluation.plan) return null;
    const plan=evaluation.plan;
    const fields=(contract.field_contracts||[]).map(field=>({
      // Never add source names to a portable decision. Unresolved bindings
      // remain explicitly source-scoped and cannot support saved profiles.
      property:field.semanticPropertyId||field.conceptRef||("source:"+field.key),
      scope:field.semanticPropertyId||field.conceptRef?"semantic":"source-local",
      occurrence:field.occurrence||"default",
      visible:!plan.visible_keys||plan.visible_keys.includes(field.key),
      disclosed:!!plan.disclosed_keys?.includes(field.key)
    }));
    const semanticNamed=fields.every(field=>field.scope==="semantic");
    const name=typeof contract.layout_link?.semantic_layout_id==="string" &&
      contract.layout_link.semantic_layout_id.trim() ? contract.layout_link.semantic_layout_id : null;
    const decision={schema:"mcel.layout-decision.v1",name,
      family:"semantic-collection",mode:plan.mode,fields,regions:[],
      ordering:"source",configuration:null,portable:!!name && semanticNamed};
    const metrics={schema:"mcel.layout-measurements.v1",
      host_width_px:evaluation.host_width_px,available_px:plan.available_px,
      intrinsic_px:plan.intrinsic_px,deficit_px:plan.deficit_px,
      unresolved_deficit_px:plan.unresolved_deficit_px||0,
      allocated_px:{...plan.allocated_px},content_minimum_px:{...plan.content_minimum_px},
      sourceBindings:(contract.field_contracts||[]).map(field=>({property:field.semanticPropertyId||field.conceptRef||null,sourceKey:field.key})),
      recovered_room_available_px:plan.recovered_room_available_px};
    return {decision,metrics};
  }
  function finishCollectionEvidence(evidence,contract) {
    const separated=separateSemanticCollectionLayout(evidence,contract);
    return separated ? {...evidence,...separated} : evidence;
  }
  // Evaluation is strictly read-only. Browser font measurement uses actual
  // rendered content. Every registered field participates in intrinsic sizing.
  function evaluateSemanticCollectionLayout(host, contract, registry) {
    try {
      const {columns,link,rows}=resolveSemanticCollection(host,contract,registry);
      const context=host.ownerDocument.createElement("canvas").getContext("2d");
      if (!context) fail("browser text measurement unavailable");
      function textWidth(node) {
        if (!node) return 0;
        context.font=node.ownerDocument.defaultView.getComputedStyle(node).font;
        return context.measureText(node.textContent||"").width;
      }
      const base={};
      for (const column of columns) {
        let widest=0;
        for (const row of rows) {
          const field=[...row.children].find(f=>f.dataset.semanticField===column.key);
          widest=Math.max(widest,textWidth(field.querySelector(".field-value")),
            textWidth(field.querySelector(".field-label")));
        }
        base[column.key]=Math.max(link.min_visible_cell_px,Math.ceil(widest)+12);
      }
      const gap=7*(columns.length-1);
      const available=Math.max(0,host.clientWidth-18-gap);
      const intrinsic=Object.values(base).reduce((sum,n)=>sum+n,0);
      // Optional semantic tiers. Legacy contracts with no tier retain their
      // original exact allocation behavior (and existing Frob evidence).
      const tiered=columns.some(c=>c.tier!==undefined);
      if (tiered) {
        if (columns.some(c=>!["primary","secondary","detail"].includes(c.tier)) ||
            link.required_keys.some(key=>columns.find(c=>c.key===key)?.tier!=="primary"))
          fail("invalid semantic priority obligations");
        const primaries=columns.filter(c=>c.tier==="primary");
        if (!primaries.length) fail("semantic collection needs a primary identifier");
        const compact=host.clientWidth<link.compact_breakpoint_px;
        const primaryWidth=primaries.reduce((sum,c)=>sum+base[c.key],0)+7*(primaries.length-1);
        const stacked=compact || primaryWidth>available;
        const visible=primaries.map(c=>c.key);
        const secondary=columns.filter(c=>c.tier==="secondary")
          .sort((a,b)=>(a.priority??100)-(b.priority??100));
        let used=primaryWidth;
        for (const c of secondary) {
          if (stacked ? c.presentation?.compactDisclosure!==true : used+7+base[c.key]<=available) {
            visible.push(c.key);
            used+=7+base[c.key];
          }
        }
        const selected=columns.filter(c=>visible.includes(c.key));
        const selectedWidth=selected.reduce((sum,c)=>sum+base[c.key],0)+7*(selected.length-1);
        const spare=stacked?0:Math.max(0,available-selectedWidth);
        const weight=selected.reduce((sum,c)=>sum+(c.tier==="primary"?2:1),0);
        const allocated={};let distributed=0;
        selected.forEach((c,i)=>{
          const gain=i===selected.length-1?spare-distributed:
            Math.floor(spare*(c.tier==="primary"?2:1)/weight);
          allocated[c.key]=base[c.key]+gain;distributed+=gain;
        });
        return finishCollectionEvidence({schema:COLLECTION_EVIDENCE_SCHEMA,status:"candidate-verified",
          host_width_px:host.clientWidth,sourceMutationAuthorized:false,
          contract_authority:"declared semantic tiers and registered MCEL components",
          plan:{mode:stacked?"stacked":"table",available_px:available,
            intrinsic_px:intrinsic,deficit_px:Math.max(0,intrinsic-available),
            unresolved_deficit_px:stacked?0:Math.max(0,selectedWidth-available),
            allocated_px:allocated,content_minimum_px:base,visible_keys:visible,
            disclosed_keys:columns.filter(c=>!visible.includes(c.key)).map(c=>c.key),
            recovered_room_available_px:spare,required_keys:link.required_keys.slice()}},contract);
      }
      const stacked=host.clientWidth<link.compact_breakpoint_px;
      const extra=stacked?0:Math.max(0,available-intrinsic);
      const weights=columns.map(c=>c.required ?
        (c.kind==="identifier"?1:(c.presentation?.text_shrinker?.enabled?3:4)):0.5);
      const weightSum=weights.reduce((a,b)=>a+b,0);
      const allocated={};let distributed=0;
      columns.forEach((column,i)=>{
        const growth=i===columns.length-1?extra-distributed:Math.floor(extra*weights[i]/weightSum);
        distributed+=growth;
        allocated[column.key]=base[column.key]+growth;
      });
      return finishCollectionEvidence({schema:COLLECTION_EVIDENCE_SCHEMA,status:"candidate-verified",
        host_width_px:host.clientWidth,sourceMutationAuthorized:false,
        contract_authority:"semantic field requirements and registered MCEL components",
        plan:{mode:stacked?"stacked":"table",available_px:available,
          intrinsic_px:intrinsic,deficit_px:Math.max(0,intrinsic-available),
          allocated_px:allocated,content_minimum_px:base,
          recovered_room_available_px:extra,required_keys:link.required_keys.slice()}},contract);
    } catch (error) {
      return {schema:COLLECTION_EVIDENCE_SCHEMA,status:"refused",reason:String(error),
        sourceMutationAuthorized:false};
    }
  }
  function linkIsMissingRequired(required, visible) {
    return !Array.isArray(required) || required.some(k=>!visible.includes(k));
  }
  function applySemanticCollectionLayout(host,contract,registry,evaluation, committedPlan = null) {
    if (!evaluation || evaluation.schema!==COLLECTION_EVIDENCE_SCHEMA ||
        evaluation.status!=="candidate-verified") return {status:"refused",reason:"no verified collection candidate"};
    const current=evaluateSemanticCollectionLayout(host,contract,registry);
    if (current.status!=="candidate-verified") return {status:"refused",reason:current.reason};
    if (current.host_width_px!==evaluation.host_width_px ||
        JSON.stringify(current.plan)!==JSON.stringify(evaluation.plan))
      return {status:"refused",reason:"stale semantic collection candidate"};
    const {rows,columns}=resolveSemanticCollection(host,contract,registry);
    const plan=committedPlan || current.plan;
    if (committedPlan) {
      const keys=new Set(columns.map(c=>c.key));
      if (!Array.isArray(plan.visible_keys) || plan.visible_keys.some(k=>!keys.has(k)) ||
          linkIsMissingRequired(contract.layout_link.required_keys,plan.visible_keys) ||
          !["table","stacked"].includes(plan.mode))
        return {status:"refused",reason:"unsafe committed collection decision"};
      if (plan.mode==="table") {
        const used=plan.visible_keys.reduce((n,k)=>n+plan.allocated_px[k],0)+
          7*Math.max(0,plan.visible_keys.length-1);
        if (!Number.isFinite(used) || used>current.plan.available_px+0.02 ||
            plan.visible_keys.some(k=>!Number.isFinite(plan.allocated_px[k]) ||
              plan.allocated_px[k]<contract.layout_link.min_visible_cell_px-0.02))
          return {status:"refused",reason:"committed tracks violate viewport constraints"};
      }
    }
    if (!collectionLayouts.has(host)) collectionLayouts.set(host,{
      initialMode:host.getAttribute("data-layout-mode"),
      initialAuthority:host.getAttribute("data-mcel-collection-layout-authority"),
      rowStyles:new Map(),fieldVisibility:new Map(),observers:[]});
    const state=collectionLayouts.get(host);
    for (const row of rows) {
      if (!state.rowStyles.has(row)) state.rowStyles.set(row,row.getAttribute("style"));
    }
    host.dataset.layoutMode=plan.mode;
    host.dataset.mcelCollectionLayoutAuthority=committedPlan ?
      "mcel-semantic-layout-continuity.lab.v1" : "mcel-semantic-layout-inference.v1";
    const visible=plan.visible_keys;
    const tracks=plan.mode==="stacked"?"minmax(0,1fr)":
      (visible?columns.filter(c=>visible.includes(c.key)):columns)
        .map(c=>plan.allocated_px[c.key].toFixed(2)+"px").join(" ");
    for (const row of rows) {
      row.style.gridTemplateColumns=tracks;
      if (visible) for (const field of row.children) {
        if (field.localName!=='mcel-field')continue; // independent presentation slot
        if (!state.fieldVisibility.has(field)) state.fieldVisibility.set(field,field.hidden);
        field.hidden=!visible.includes(field.dataset.semanticField);
      }
    }
    return {status:"pass",plan,authority:host.dataset.mcelCollectionLayoutAuthority,
      sourceMutationAuthorized:false};
  }
  function clearSemanticCollectionLayout(host) {
    const state=collectionLayouts.get(host);
    if (!state) return;
    for (const observer of state.observers) observer.disconnect();
    for (const [field,hidden] of state.fieldVisibility) field.hidden=hidden;
    if (state.collectionOriginalStyle !== undefined) {
      const collection=host.querySelector("mcel-collection");
      if (collection) {
        if (state.collectionOriginalStyle===null) collection.removeAttribute("style");
        else collection.setAttribute("style",state.collectionOriginalStyle);
      }
    }
    for (const [row,style] of state.rowStyles) {
      if (style===null) row.removeAttribute("style");
      else row.setAttribute("style",style);
    }
    if (state.initialMode===null) host.removeAttribute("data-layout-mode");
    else host.setAttribute("data-layout-mode",state.initialMode);
    if (state.initialAuthority===null) host.removeAttribute("data-mcel-collection-layout-authority");
    else host.setAttribute("data-mcel-collection-layout-authority",state.initialAuthority);
    // Chromium can serialize an empty style after computed-grid reads.
    // Mirror the canonical tree cleanup and restore exact attribute absence.
    for (const [row,style] of state.rowStyles) if (style===null) {
      row.setAttribute("style","");row.removeAttribute("style");
    }
    collectionLayouts.delete(host);
  }
  function mountSemanticCollectionLayout(host,contract,registry,
      {observeResize=true,continuity="off",previousState=null}={}) {
    if (collectionLayouts.has(host)) return {status:"refused",reason:"semantic collection already mounted"};
    if (!["off","lab"].includes(continuity)) return {status:"refused",reason:"unknown continuity mode"};
    const active=continuity==="lab";
    const selector=active?global.McelLayoutContinuity:null;
    if (active && (!selector || typeof selector.planCollection!=="function"))
      return {status:"refused",reason:"opt-in continuity selector not loaded"};
    let currentContract=contract;
    let committed=previousState;
    const evaluation=evaluateSemanticCollectionLayout(host,currentContract,registry);
    const select=(ev)=>{
      if (!active || ev.status!=="candidate-verified")return {plan:null,state:committed,record:null};
      const rows=[...host.querySelectorAll("mcel-collection > mcel-row")];
      return selector.planCollection({evaluation:ev,columns:currentContract.field_contracts,
        link:currentContract.layout_link,previous:committed,
        rowIds:rows.map(row=>row.dataset.rowId)});
    };
    let initialCommit;
    try {initialCommit=select(evaluation);} catch(err) {
      return {status:"refused",reason:"continuity planner: "+String(err),evaluation};
    }
    const initial=applySemanticCollectionLayout(host,currentContract,registry,evaluation,initialCommit.plan);
    if (initial.status!=="pass") return {...initial,evaluation};
    const state=collectionLayouts.get(host);
    const stableRows=(commit)=>{
      if (!active || !commit)return;
      const collection=host.querySelector("mcel-collection");
      if (state.collectionOriginalStyle===undefined)state.collectionOriginalStyle=collection.getAttribute("style");
      collection.style.display="flex";
      collection.style.flexDirection="column";
      const order=new Map(commit.rowOrder.map((id,i)=>[id,i]));
      for (const row of collection.children) {
        if (!state.rowStyles.has(row))state.rowStyles.set(row,row.getAttribute("style"));
        row.style.order=String(order.get(row.dataset.rowId)??order.size);
      }
    };
    if (active) {committed=initialCommit.state;stableRows(committed);}
    let scheduled=false;
    const reflow=(nextContract=null)=>{
      if (nextContract)currentContract=nextContract;
      const latest=evaluateSemanticCollectionLayout(host,currentContract,registry);
      let next;
      try {next=select(latest);} catch(error) {
        host.dataset.mcelCollectionContinuity="refused";
        return {status:"refused",reason:String(error)};
      }
      const applied=applySemanticCollectionLayout(host,currentContract,registry,latest,next.plan);
      if (applied.status!=="pass") {
        host.dataset.mcelCollectionContinuity="refused";
        return applied;
      }
      if (active) {
        committed=next.state;
        stableRows(committed);
        host.dataset.mcelCollectionContinuity=next.record.action;
      }
      return {...applied,record:next.record};
    };
    const schedule=()=>{
      if (scheduled)return;
      scheduled=true;
      host.ownerDocument.defaultView.requestAnimationFrame(()=>{scheduled=false;reflow();});
    };
    if (observeResize) {
      const view=host.ownerDocument.defaultView;
      if (typeof view.ResizeObserver==="function") {
        const observer=new view.ResizeObserver(schedule);observer.observe(host);state.observers.push(observer);
      } else {
        view.addEventListener("resize",schedule);
        state.observers.push({disconnect:()=>view.removeEventListener("resize",schedule)});
      }
      const mutation=new view.MutationObserver(schedule);
      mutation.observe(host,{subtree:true,childList:true});state.observers.push(mutation);
    }
    return {status:"pass",initial,evaluation,refresh:reflow,
      getCommittedState:()=>committed ? JSON.parse(JSON.stringify(committed)) : null,
      commitSourceRowOrder:()=>{
        if (!active)return {status:"unavailable"};
        committed={...committed,rowOrder:[]};
        return reflow();
      },
      unmount:()=>clearSemanticCollectionLayout(host)};
  }

  // Shared workspace layout consumer for paired IR. The Python composer owns
  // semantic grouping; this module alone resolves capacity and DOM placement.
  // Once mounted, a region is never reconstructed or detached on a tab/resize.
  function mountWorkspacePlan(tree, plan, regionElements) {
    if (!tree || !plan || !(regionElements instanceof Map)) fail("workspace-plan-mount-requires-bound-dom");
    const doc=tree.ownerDocument;
    const win=doc.defaultView;
    const make=(tag,attrs={})=>{
      const el=doc.createElement(tag);
      for(const [key, val] of Object.entries(attrs))el.setAttribute(key,String(val));
      return el;
    };
    const surface=make("div",{"data-mcel-workspace-layout":"", "data-mcel-layout-rung":"wide"});
    const panels=[];
    const zoneHosts=new Map();
    const modeSubtabs=new Map((plan.zones.find(zone=>zone.id==="workspace")?.modeSubtabs||[])
      .map(spec=>[spec.equals,spec]));
    let stopped=false, lastRung="", scheduled=false;
    for (const zone of plan.zones) {
      const holder=make("section",{"data-mcel-zone":zone.id,"data-mcel-zone-kind":zone.kind});
      if(zone.id==="navigator") {
        // Details is a genuine narrow-screen disclosure, not an app-specific menu.
        const disclosure=make("details",{"data-mcel-navigation-disclosure":""});
        const summary=make("summary");summary.textContent="Navigation";
        disclosure.append(summary);
        for (const id of zone.members) disclosure.append(regionElements.get(id));
        holder.append(disclosure);
      } else if(zone.kind==="tab-group") {
        const tabs=make("div",{role:"tablist","aria-label":"Workspace tools","data-mcel-tool-tabs":""});
        const buttons=[];
        const suffix=String(plan.fingerprint).slice(-12);
        const activate=(index,focus=false)=>{
          buttons.forEach(({button,panel},i)=>{
            const selected=i===index;
            button.setAttribute("aria-selected",String(selected));
            button.tabIndex=selected?0:-1;
            panel.hidden=!selected;
          });
          if(focus) buttons[index].button.focus();
        };
        zone.members.forEach((id,i)=>{
          const region=regionElements.get(id);
          const title=region.querySelector("h2,h3,h4")?.textContent?.trim() || id.split(".").pop().replace(/[-_]/g," ");
          const tabId="mcel-tool-tab-"+suffix+"-"+i;
          const panelId="mcel-tool-panel-"+suffix+"-"+i;
          const button=make("button",{type:"button",id:tabId,role:"tab","aria-controls":panelId,"aria-selected":"false"});
          button.textContent=title;
          const panel=make("div",{id:panelId,role:"tabpanel","aria-labelledby":tabId,"data-mcel-tool-panel":""});
          panel.append(region);
          tabs.append(button);holder.append(panel);
          buttons.push({button,panel});panels.push(panel);
          button.addEventListener("click",()=>activate(i));
          button.addEventListener("keydown",event=>{
            const step=event.key==="ArrowRight"?1:event.key==="ArrowLeft"?-1:0;
            const next=event.key==="Home"?0:event.key==="End"?buttons.length-1:step?(i+step+buttons.length)%buttons.length:null;
            if(next!==null){event.preventDefault();activate(next,true);}
          });
        });
        holder.prepend(tabs);
        activate(Math.max(0,zone.members.indexOf(zone.default)));
      } else if(zone.id==="workspace" && Array.isArray(zone.modePairs) && zone.modePairs.length){
        // Preserve each region node and event handler. The planner derives
        // pair evidence from semantic result bindings; the layout engine only
        // consumes and lays out the verified, source-bound relationship.
        const assigned=new Set();
        for(const mode of zone.modePairs){
          const group=make("div",{"data-mcel-mode-group":mode.equals});
          for(const pair of mode.pairs){
            if(assigned.has(pair.source)||assigned.has(pair.result) ||
               !zone.members.includes(pair.source)||!zone.members.includes(pair.result))
              fail("workspace-mode-pair-coverage");
            const row=make("div",{"data-mcel-input-result-pair":""});
            row.append(regionElements.get(pair.source),regionElements.get(pair.result));
            group.append(row);assigned.add(pair.source);assigned.add(pair.result);
          }
          const subviews=modeSubtabs.get(mode.equals);
          if(subviews){
            if(mode.pairs.length || mode.unpaired.length!==subviews.members.length ||
                mode.unpaired.some((id,i)=>id!==subviews.members[i]))
              fail("workspace-mode-subtab-coverage");
            const tablist=make("div",{role:"tablist","aria-label":"Workspace subviews",
              "data-mcel-workspace-subtabs":""});
            const controls=[];
            const suffix=String(plan.fingerprint).slice(-12);
            const activate=(index,focus=false)=>{
              controls.forEach(({button,panel},i)=>{
                const selected=i===index;
                button.setAttribute("aria-selected",String(selected));
                button.tabIndex=selected?0:-1;
                panel.hidden=!selected;
              });
              if(focus)controls[index].button.focus();
            };
            subviews.members.forEach((id,i)=>{
              if(assigned.has(id)||!zone.members.includes(id))fail("workspace-mode-subtab-unassigned");
              const region=regionElements.get(id);
              const title=region.querySelector("h2,h3,h4")?.textContent?.trim() || id.split(".").pop().replace(/[-_]/g," ");
              const tabId="mcel-subtab-"+suffix+"-"+i;
              const panelId="mcel-subpanel-"+suffix+"-"+i;
              const button=make("button",{type:"button",id:tabId,role:"tab",
                "aria-controls":panelId,"aria-selected":"false"});
              button.textContent=title;
              const panel=make("div",{id:panelId,role:"tabpanel","aria-labelledby":tabId,
                "data-mcel-workspace-subview":""});
              panel.append(region);
              tablist.append(button);
              controls.push({button,panel});panels.push(panel);
              button.addEventListener("click",()=>activate(i));
              button.addEventListener("keydown",event=>{
                const step=event.key==="ArrowRight"?1:event.key==="ArrowLeft"?-1:0;
                const next=event.key==="Home"?0:event.key==="End"?controls.length-1:
                  step?(i+step+controls.length)%controls.length:null;
                if(next!==null){event.preventDefault();activate(next,true);}
              });
            });
            group.append(tablist);
            controls.forEach(({panel})=>group.append(panel));
            subviews.members.forEach(id=>assigned.add(id));
            activate(0);
          }else{
            for(const id of mode.unpaired){
              if(assigned.has(id)||!zone.members.includes(id))fail("workspace-mode-unpaired-coverage");
              group.append(regionElements.get(id));assigned.add(id);
            }
          }
          holder.append(group);
        }
        // Non-mode primary regions are allowed and retain their authored order.
        for(const id of zone.members)if(!assigned.has(id))holder.append(regionElements.get(id));
      } else {
        for (const id of zone.members)holder.append(regionElements.get(id));
      }
      zoneHosts.set(zone.id,holder);
      surface.append(holder);
    }
    // The activity zone follows its associated inspector when one exists.
    // Nest the original node rather than copying receipts or moving effects.
    const statusSpec=plan.zones.find(zone=>zone.id==="status");
    if(statusSpec?.ladder?.wide?.startsWith("inspector-after-")) {
      const inspectorId=statusSpec.ladder.wide.slice("inspector-after-".length);
      if(!["tools","details"].includes(inspectorId) || !zoneHosts.has(inspectorId) ||
          ["medium","narrow"].some(k=>statusSpec.ladder[k]!==statusSpec.ladder.wide))
        fail("invalid-inspector-activity-placement");
      zoneHosts.get(inspectorId).append(zoneHosts.get("status"));
      zoneHosts.get("status").setAttribute("data-mcel-inspector-activity","");
    }
    // The plan is the placement authority. Do not fold authored inspectors,
    // controls into the primary workspace: that destroys independent scroll
    // ownership. Evidence is only nested when the plan explicitly pairs it.
    if (!zoneHosts.has("workspace")) fail("workspace-anchor-unassigned");
    const navigationZone=zoneHosts.get("navigator") ||
      make("aside",{"data-mcel-zone":"navigator",role:"navigation", "aria-label":"Application navigation"});
    if (!zoneHosts.has("navigator")){
      // Identity remains visible for an app with no authored navigator. The
      // authored controls still occupy their own planned toolbar zone.
      surface.prepend(navigationZone);
    }
    surface.setAttribute("data-mcel-viewport-composed","");
    tree.setAttribute("data-mcel-planned-root", "");
    tree.append(surface);
    const navigator=surface.querySelector("[data-mcel-navigation-disclosure]");
    // Interpret the complete authored/derived ladder as a grid instruction.
    // A zone with no supported placement fails loudly: a verified plan may
    // never be silently reduced to DOM order or fixed CSS at some viewport.
    const compose=(rung)=>{
      const placement=new Map();
      for(const zone of plan.zones){
        const p=zone.ladder?.[rung];
        const supported={controls:["top"],navigator:["dock-start","disclosure-before-anchor"],
          workspace:["anchor"],tools:["dock-end","dock-bottom","disclosure-after-anchor"],
          details:["dock-end","dock-bottom","disclosure-after-anchor"],
          status:["inspector-after-tools","inspector-after-details","dock-end","dock-bottom","disclosure-after-anchor"]};
        if(!supported[zone.id]?.includes(p))fail("unsupported-workspace-placement:"+zone.id+":"+p);
        placement.set(zone.id,p);
      }
      const has=id=>placement.has(id);
      if(!has("workspace"))fail("workspace-anchor-unassigned");
      const navSide=placement.get("navigator")==="dock-start";
      const toolSide=placement.get("tools")==="dock-end";
      const detailSide=placement.get("details")==="dock-end";
      const statusSide=placement.get("status")==="dock-end";
      const before=placement.get("navigator")==="disclosure-before-anchor";
      const after=placement.get("tools")==="dock-bottom" ||
        placement.get("tools")==="disclosure-after-anchor";
      const detailsAfter=["dock-bottom","disclosure-after-anchor"].includes(placement.get("details"));
      const statusAfter=["dock-bottom","disclosure-after-anchor"].includes(placement.get("status"));
      if([toolSide,detailSide,statusSide].filter(Boolean).length>1)
        fail("conflicting-inspector-activity-side-rails");
      const columns=(navSide?1:0)+1+(toolSide||detailSide||statusSide?1:0);
      const areaRows=[], rowTracks=[];
      const row=(name)=>Array(columns).fill(name);
      const add=(cells,track)=>{areaRows.push(cells);rowTracks.push(track);};
      if(!has("navigator"))add(row("navigator"),"max-content");
      if(has("controls"))add(row("controls"),"minmax(0, min(16dvh, 115px))");
      if(before)add(row("navigator"),"minmax(0, min(22dvh, 160px))");
      const central=[];
      if(navSide)central.push("navigator");
      central.push("workspace");
      if(toolSide)central.push("tools");
      if(detailSide)central.push("details");
      if(statusSide)central.push("status");
      add(central,"minmax(0, 1fr)");
      if(after)add(row("tools"),rung==="narrow"?
        "minmax(0, min(20dvh, 140px))":rung==="medium"?
        "minmax(0, min(22dvh, 160px))":"minmax(0, min(26dvh, 200px))");
      if(detailsAfter)add(row("details"),rung==="narrow"?
        "minmax(0, min(15dvh, 110px))":"minmax(0, min(18dvh, 130px))");
      if(statusAfter)add(row("status"),"minmax(0, min(28dvh, 230px))");
      if(areaRows.some(c=>c.length!==columns))fail("workspace-grid-nonrectangular");
      // Viewport geometry is solved once at the layout root. Each semantic
      // zone owns its own scroll; nested records cannot create an extra rail.
      const tracks=[];
      if(navSide)tracks.push("minmax(165px, .29fr)");
      tracks.push("minmax(0, 1fr)");
      if(toolSide||detailSide||statusSide)tracks.push("minmax(205px, .38fr)");
      surface.style.gridTemplateColumns=tracks.join(" ");
      surface.style.gridTemplateRows=rowTracks.join(" ");
      surface.style.gridTemplateAreas=areaRows.map(c=>'"'+c.join(" ")+'"').join(" ");
      if(!has("navigator"))navigationZone.style.gridArea="navigator";
      for(const [id,p] of placement){
        const zone=zoneHosts.get(id);
        // Nested activity belongs to the inspector's flex stack, not to a
        // phantom grid row. It retains its own semantic node and receipts.
        zone.style.gridArea=p.startsWith("inspector-after-")?"auto":id;
        zone.setAttribute("data-mcel-placement",p);
      }
    };
    const resolve=()=>{
      if(stopped)return;
      const width=Math.max(1,Math.round(tree.getBoundingClientRect().width || tree.parentElement?.getBoundingClientRect().width || doc.documentElement.clientWidth || 320));
      const rung=width>=980?"wide":width>=680?"medium":"narrow";
      if(rung===lastRung)return;
      compose(rung);
      surface.setAttribute("data-mcel-layout-rung",rung);
      if(navigator){
        if(rung!=="narrow")navigator.open=true;
        else if(lastRung!=="narrow")navigator.open=true;
      }
      lastRung=rung;
    };
    const refresh=()=>{if(!stopped)resolve();};
    const schedule=()=>{
      if(scheduled||stopped)return;
      scheduled=true;
      win.requestAnimationFrame(()=>{scheduled=false;resolve();});
    };
    let observer=null;
    if(typeof win.ResizeObserver==="function"){
      observer=new win.ResizeObserver(schedule);observer.observe(tree);
    }else win.addEventListener("resize",schedule);
    schedule();
    return Object.freeze({refresh,getRung:()=>lastRung,unmount:()=>{
      stopped=true;observer?.disconnect();
      if(!observer)win.removeEventListener("resize",schedule);
    }});
  }

  global.McelSemanticLayoutInference = Object.freeze({SCHEMA, OPERATION_ROLES,
    planOperationalPresentation, planNativeOperationalPresentation, mountOperationalPresentation, ADAPTIVE_SCHEMA, TREE_SCHEMA,
    evaluateSemanticCollectionLayout, separateSemanticCollectionLayout, applySemanticCollectionLayout,
    mountSemanticCollectionLayout, clearSemanticCollectionLayout,
    canonicalLayoutTree, evaluateCanonicalLayoutTree, separateCanonicalTreeLayout, applyCanonicalLayoutTree, clearCanonicalLayoutTree,
    mountCanonicalLayoutTree, unmountCanonicalLayoutTree,
    FORM_SHAPE_SCHEMA, minimumFormInsets, formUsedCorners,
    evaluateFormShapeLayout, applyFormShapeLayout, clearFormShapeLayout,
    inferWorkspaceLayout, applyWorkspaceLayout, clearWorkspaceLayout, mountWorkspacePlan,
    adaptiveContract, evaluateAdaptiveControlGrid, applyAdaptiveControlGrid,
    evaluateAdaptiveControlGroup, applyAdaptiveControlGroup,
    reflowAdaptiveControlGrids, clearAdaptiveControlGrids});
})(typeof window === "undefined" ? globalThis : window);
