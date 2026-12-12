# MCEL Calculator Requirements

## Status

This is the documentation-first requirements contract for the Calculator app.

Calculator is the canonical paired native MCEL application. Its authored sources
are `mcel_apps/calculator/application.html` and `application.js`, compiled to
normalized IR and mounted by `main_computer/mcel_calculator_expanded_host.py`
on `/applications/calculator`. The shared semantic operational runtime owns
rendering, layout, intent execution and receipts. The deterministic Calculator
core and capability ports remain the computation and service boundaries.
The legacy SPA, handwritten adapter and host-bound proof path are retired.

The current semantic runtime is intentionally lane-explicit:

```text
local arithmetic: deterministic browser evaluation
local arithmetic implementation: deterministic parser/evaluator in calculator-core.js
local graphing: deterministic parser/evaluator and canvas rendering in calculator-core.js
Mathics: explicit symbolic backend request
model arithmetic/graph/Mathics: explicit embedded Chat Console requests and reviewed handoffs
result Q&A: explicit embedded Chat Console request over a visible calculator context snapshot
hidden file/Git/shell/package/publish mutation: prohibited
```

The requirements registry parses this document. MCEL Lab and the repository truth
audit compare it with app blueprints, native bindings, surface policy, runtime
evidence and acceptance evidence. This document is specification evidence, not
implementation proof. Calculator should be the small reference app; runtime
conformance, isolated effect coverage and live provider evidence remain distinct.


## Roadmap use case: compare monthly costs

This use case is the roadmap for the rest of this document. It forces Calculator to behave like a complete mathematical workbench instead of a single expression box, while keeping the app bounded, deterministic, and safe.

A user wants to compare two pricing options:

```text
Option A = $18/month flat
Option B = $10/month + $0.08 per use
```

The Calculator should help the user find the break-even point, compare values at a few usage levels, plot both formulas, and explain the result in plain language. The deterministic calculation remains authoritative; model help may explain the result but must not change it.

```mcel-use-case
id: calculator.use-case.compare-monthly-costs
app: calculator
status: draft
type: roadmap-use-case
primary_object: CalculationScenario
user_goal: >
  Compare two monthly pricing formulas, identify the break-even point, inspect
  sample values, plot the relationship, and explain the result without leaving
  Calculator.
scenario:
  option_a: "A(x) = 18"
  option_b: "B(x) = 10 + 0.08x"
  break_even_equation: "18 = 10 + 0.08x"
  expected_break_even: "x = 100"
requires:
  - named formulas or a visible comparison workspace
  - deterministic expression evaluation
  - sample-value comparison for x = 25, 50, 100, and 200
  - graphing both formulas on the same canvas
  - result history or comparison evidence
  - plain-language explanation tied to the deterministic result
  - parse/evaluation status visible near the result
acceptance:
  - The break-even calculation returns x = 100.
  - The comparison shows Option B cheaper below 100 uses.
  - The comparison shows both options equal at 100 uses.
  - The comparison shows Option A cheaper above 100 uses.
  - The graph shows both formulas crossing at x = 100.
  - The explanation matches the deterministic result.
  - The explanation cannot override or silently change the computed answer.
  - No files, Git state, remotes, packages, or shell commands are changed.
layout_implications:
  - expression/comparison workspace must remain visually primary
  - graph canvas must be owned output, not an unrelated decoration
  - explanation must sit near result evidence but remain secondary
  - history/comparison state must be visible enough to support reasoning
  - advanced symbolic/model lanes must not obscure the core calculation path
```

```mcel-app
id: calculator
title: Calculator
status: specified
current_runtime_status: native-paired-runtime
current_semantic_runtime_scope: native-intent-and-isolated-effect-evidence
target_runtime_status: full-application-semantic-runtime
dominant_object: CalculationSession
primary_user_goal: >
  Enter arithmetic expressions, inspect results, draw graphs, run explicit
  symbolic evaluations, and ask contextual questions without hidden filesystem,
  remote-sync, or command-execution side effects.
current_sources:
  - mcel_apps/calculator/application.html
  - mcel_apps/calculator/application.js
  - main_computer/mcel_calculator_expanded_host.py
  - main_computer/web/applications/scripts/calculator-core.js
  - main_computer/web/applications/scripts/mcel-calculator-expanded-port.js
  - main_computer/web/applications/scripts/calculator-capabilities.js
  - main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js
  - main_computer/web/applications/scripts/mcel-semantic-chat-console.js
semantic_adapter:
  - main_computer/web/applications/scripts/mcel-calculator-expanded-port.js
verification:
  - tests/test_mcel_calculator_expanded.py
  - tests/test_mcel_calculator_functional_parity_frob.py
  - tests/test_mcel_calculator_acceptance.py
  - tests/test_mcel_calculator_ai_tool.py
  - tests/test_mcel_calculator_semantic_parity_migration.py
```

## Semantic app form

Calculator is defined by calculation subjects, deterministic actions, owned compute
work surfaces, supporting explanation context, feedback about evaluation state,
and explicit helper transients. Visual arrangement is inferred from those
semantics; the contract does not require a specific physical slot.

```mcel-form-primitive
id: calculator.form.subject.calculation-session
app: calculator
status: specified
primitive: subject
meaning: The active calculation scenario, including expressions, graph inputs, symbolic requests, result history, and explanation context.
relationships:
  - Arithmetic expressions, graph inputs, symbolic requests, and result explanations belong to the same calculation session subject.
  - Deterministic numeric result evidence remains canonical for computed answers.
  - Model explanations and symbolic evaluations are derived evidence, not silent replacements for computed results.
constraints:
  - Calculation identity must remain traceable across evaluate, graph, ask, and symbolic helper actions.
  - Helper evidence must not mutate the canonical expression or result without an explicit user action.
  - No calculation subject may imply filesystem, repository, package, or shell mutation.
```

```mcel-form-primitive
id: calculator.form.action.evaluate-and-explain
app: calculator
status: specified
primitive: action
meaning: The user asks Calculator to evaluate expressions, draw graphs, request symbolic results, or explain deterministic output.
relationships:
  - Evaluation derives result evidence from the active calculation session.
  - Graphing derives visual evidence from expression and range state.
  - Explanation actions must cite or preserve the deterministic result they explain.
constraints:
  - Evaluation and graphing stay local and deterministic.
  - Symbolic/model helpers run only through explicit helper actions.
  - Failed parsing or evaluation must produce visible feedback instead of mutating unrelated state.
```

```mcel-form-primitive
id: calculator.form.work-surface.deterministic-compute
app: calculator
status: specified
primitive: work-surface
meaning: The primary stable work surface where expression input, numeric result evidence, graph output, and helper results remain tied to the active calculation session.
relationships:
  - Enables expression evaluation, graph inspection, sample comparison, symbolic helper use, and result explanation.
  - Keeps computed result evidence authoritative over helper prose.
  - Presents derived graph or helper evidence as part of the same calculation task.
constraints:
  - The primary compute surface must remain visible and usable while Calculator is active.
  - Derived helper output must not claim authority over deterministic result evidence.
  - Transient helper activity must not obscure the calculation path beyond its explicit operation.
```

```mcel-form-primitive
id: calculator.form.context.result-evidence
app: calculator
status: specified
primitive: context
meaning: Supporting context that explains formulas, ranges, history, parse state, graph evidence, and helper outputs for the active calculation session.
relationships:
  - Explains why a result, graph, symbolic response, or model explanation belongs to the current calculation.
  - Connects validation failures to the input or helper action that produced them.
  - Helps users compare values without changing the calculation subject.
constraints:
  - Context must remain subordinate to deterministic result evidence.
  - Parse and validation context must identify the affected input or operation.
  - Explanation context must not hide whether the result came from local evaluation, symbolic evaluation, or model help.
```

```mcel-form-primitive
id: calculator.form.feedback.validation-and-compute-state
app: calculator
status: specified
primitive: feedback
meaning: Ambient and noticeable feedback about parse validity, compute success, graph readiness, helper status, and contract health.
relationships:
  - Observes evaluation state, validation failures, helper activity, and runtime integrity.
  - Supports user, developer, and automation audiences without changing the calculation session.
  - Can be summarized compactly or expanded into findings when investigation is needed.
constraints:
  - Feedback must not interrupt ordinary calculation unless an operation fails or becomes unsafe.
  - Feedback must not cover or replace the primary compute surface.
  - Feedback must distinguish current active issues from historical or resolved issues.
```

```mcel-form-primitive
id: calculator.form.transient.explicit-helper-evaluation
app: calculator
status: specified
primitive: transient
meaning: Temporary helper activity for symbolic evaluation, model explanation, graph redraw, or validation recovery.
relationships:
  - Supports explicit helper actions without becoming the calculation session itself.
  - May produce derived evidence, receipts, warnings, or recovery instructions.
  - Ends when the helper action resolves, is dismissed, or is superseded by a new calculation action.
constraints:
  - Helper transients require user initiation or a visible lifecycle trigger.
  - Helper transients must preserve the active calculation subject and deterministic result evidence.
  - Helper transients must not perform hidden filesystem, repository, network-publish, package, or shell operations.
```


## Product law

Calculator is not a terminal, notebook, or hidden code runner. It is a deterministic local compute surface with explicit helper lanes.

Its core law is:

```text
Arithmetic and graphing are local and deterministic.
Model help proposes expressions or explanations; it does not silently mutate state.
Mathics symbolic evaluation is an explicit user action with bounded receipt.
No calculator save, graph, ask, or evaluate action writes project files, pushes remotes, installs packages, or runs arbitrary commands.
```

```mcel-requirement
id: calculator.compute.local-deterministic
app: calculator
status: specified
type: product-law
aspect: compute
object: CalculationSession
requirement: >
  Basic arithmetic and graphing must be treated as local deterministic
  calculations. The same expression and range inputs should produce the same
  result or the same validation error without hidden network, file, or remote
  mutation side effects.
current_state: >
  The current frontend has local arithmetic evaluation and local graph rendering
  controls. Model and Mathics helper lanes are separate explicit actions.
acceptance:
  - Basic expression evaluation works without contacting a model provider.
  - Graph drawing works from the expression and axis-range fields.
  - Invalid expressions show a visible error instead of mutating unrelated UI state.
  - Repeating the same valid expression produces the same displayed result.
  - Local evaluate and draw actions do not write files, push remotes, or run shell commands.
```

```mcel-requirement
id: calculator.expression.sanitized-parser
app: calculator
status: specified
type: safety-law
aspect: compute
object: ArithmeticExpression
requirement: >
  Arithmetic expression evaluation must accept only the documented calculator
  expression grammar. The target implementation should be parser-owned rather
  than general JavaScript execution, even when the current sanitizer limits the
  character set before evaluation.
current_state: >
  Calculator arithmetic and graph expressions are parsed by the DOM-independent
  calculator-core-v1 runtime. Arithmetic accepts only numbers, parentheses,
  unary signs, multiplication, division, modulo, addition, and subtraction.
  The runtime reports normalized input, grammar, parse status, parser failure
  code, token count, and final numeric result without invoking JavaScript
  Function or eval-style execution.
target_state: >
  Calculator DSL projection should preserve this parser-owned core as the
  deterministic implementation behind the stable HTML and runtime facade.
acceptance:
  - Letters and unsupported tokens are rejected or stripped before evaluation.
  - Non-finite results surface a readable error.
  - The parser reports the normalized expression used for the result.
  - Arbitrary JavaScript names, member access, assignment, imports, and command execution are impossible.
```

```mcel-requirement
id: calculator.graph.canvas-owned-output
app: calculator
status: specified
type: layout-law
aspect: layout
object: GraphSurface
requirement: >
  The graph canvas is the primary output surface for graphing mode. It owns its
  drawing area and resize behavior, but it must not become a scroll owner for
  the entire app or hide expression, range, and status controls.
current_state: >
  The live app has calculator-graph-canvas, calculator-graph-expression,
  axis-range fields, graph draw/reset controls, and a graph status surface.
acceptance:
  - The graph canvas remains visible in graphing mode.
  - Axis-range controls remain visually associated with the graph.
  - Graph status remains near the canvas.
  - Graph rendering does not push the mode toolbar or result status offscreen.
  - MCEL Lab can classify the canvas as element.compute.graph-surface.
```

```mcel-requirement
id: calculator.model-help.non-mutating
app: calculator
status: specified
type: safety-law
aspect: actions
object: ModelSuggestion
requirement: >
  Model-assisted word-problem and graph-prompt actions may propose expressions,
  but they must not silently evaluate, persist, send remote sync, or rewrite
  calculator state without the user's visible action boundary.
current_state: >
  The embedded Chat Console provides one model terminus. Typed suggestions require
  an explicit user handoff before changing Calculator fields or executing computation.
acceptance:
  - The Help notebook and reviewed handoff actions are distinct from local evaluate/draw controls.
  - A failed model response leaves the previous calculation state understandable.
  - Model output is constrained to expression suggestion or explanation context.
  - No model ask action writes files or performs remote Git operations.
```

```mcel-requirement
id: calculator.mathics.explicit-evaluate
app: calculator
status: specified
type: execution-boundary
aspect: actions
object: SymbolicExpression
requirement: >
  Mathics symbolic evaluation is allowed only as an explicit Calculator action
  with visible input, visible status, and visible output or error. It must be
  documented as a separate backend evaluation lane, not confused with local
  arithmetic or arbitrary terminal execution.
current_state: >
  The native app uses the explicit Mathics preparation and evaluation endpoints.
  Model-assisted expression generation belongs to embedded Chat Console, not the retired Mathics ask intent.
acceptance:
  - Blank Mathics expressions are rejected with a validation error.
  - Evaluate Mathics is not triggered by graph draw, basic equals, or Q&A.
  - The output panel shows success, error, and diagnostics clearly.
  - Mathics evaluation has a bounded request/timeout contract.
  - The UI never presents Mathics as unrestricted shell execution.
```

```mcel-requirement
id: calculator.qa.context-readonly
app: calculator
status: specified
type: product-law
aspect: evidence
object: ResultQuestion
requirement: >
  Calculator Q&A may read the current arithmetic, graph, and Mathics context to
  explain results. It must be read-only with respect to calculation state unless
  a separate explicit action copies a suggestion into an input field.
current_state: >
  The embedded Chat Console accepts result questions with a Calculator-scoped
  context snapshot. Blank questions must be refused; the answer is notebook output.
acceptance:
  - Blank questions are rejected.
  - Q&A receives current calculator context.
  - Q&A output appears in the embedded notebook answer region.
  - Q&A does not alter the arithmetic expression, graph expression, or Mathics expression by default.
```

```mcel-requirement
id: calculator.evidence.near-result
app: calculator
status: specified
type: product-law
aspect: evidence
object: CalculationResult
requirement: >
  Every calculation result must have nearby evidence explaining which expression,
  mode, and inputs produced it. Errors must be first-class result states, not
  hidden console-only failures.
current_state: >
  The current app has calculator-result and calculator-graph-status surfaces,
  plus Mathics evaluation status/output surfaces.
acceptance:
  - Basic result status is adjacent to the expression display.
  - Graph status is adjacent to the graph canvas.
  - Mathics status and output are adjacent to the symbolic input.
  - Errors preserve enough context to retry or correct input.
```

```mcel-requirement
id: calculator.no-persistence-side-effects
app: calculator
status: specified
type: safety-law
aspect: actions
object: CalculationSession
requirement: >
  Calculator mode switching, local evaluation, graphing, model prompts, Q&A,
  chat, and Mathics evaluation must not save project files, create checkpoints,
  commit Git history, push remotes, install dependencies, or mutate unrelated
  app state as implicit side effects.
acceptance:
  - No Calculator primary action writes repository files.
  - No Calculator primary action creates Git commits.
  - No Calculator primary action pushes or pulls remotes.
  - Any future export/share/save feature is advanced, explicit, and receipted.
```

```mcel-requirement
id: calculator.layout.primary-surface
app: calculator
status: specified
type: layout-law
aspect: layout
object: CalculatorWorkspace
requirement: >
  Calculator layout should keep the active compute mode visually dominant while
  keeping helper surfaces secondary. Arithmetic, graphing, Mathics, Q&A, and chat
  must not compete as equal primary surfaces at the same time on constrained viewports.
current_state: >
  The live shell contains a mode toolbar, basic arithmetic pane, scientific
  graphing panel, Mathics panel, Q&A panel, and embedded chat panel.
acceptance:
  - Active mode has the clearest primary surface.
  - Helper panels are visually secondary or collapsible when space is limited.
  - Result/status evidence remains visible when helper panels expand.
  - MCEL Lab can infer primary, inspector, evidence, and notebook/helper regions.
```

```mcel-requirement
id: calculator.accessibility.visible-control-names
app: calculator
status: specified
type: accessibility-law
aspect: a11y
object: CalculatorControl
requirement: >
  Calculator controls must expose clear names and roles so MCEL Lab, assistive
  technology, and acceptance tests can identify mode switches, digit/operator
  controls, evaluate actions, graph controls, symbolic actions, and Q&A actions.
current_state: >
  The live DOM includes aria labels, data-mc-widget labels, data-mc-component
  labels, and button text across the calculator surface.
acceptance:
  - Mode buttons have clear labels.
  - Expression inputs have clear labels.
  - Digit and operator buttons are identifiable.
  - Graph draw/reset controls are identifiable.
  - Mathics and Q&A actions are identifiable.
```

## Layout regions

```mcel-region
id: calculator.region.mode-toolbar
app: calculator
status: specified
region: mode-switcher-toolbar
role: mode-switcher
responsibility: >
  Own mode selection between arithmetic and scientific/graphing surfaces without
  evaluating expressions or hiding the user's current calculation context.
layout_zone: actions
object: CalculationMode
contains:
  - Basic mode action
  - Scientific Graphing mode action
layout_laws:
  - remains above mode-specific compute surfaces
  - never triggers hidden evaluation while switching modes
  - preserves the user's current expression state when practical
```

```mcel-region
id: calculator.region.arithmetic-panel
app: calculator
status: specified
region: primary-calculation-surface
role: primary-work-surface
responsibility: >
  Own the ordinary arithmetic workflow by keeping expression input, local
  actions, and deterministic result evidence visually connected.
layout_zone: primary
object: ArithmeticExpression
contains:
  - arithmetic expression display
  - numeric and operator keypad
  - local result status
  - result Q&A entry point
layout_laws:
  - expression, keypad, and result status stay visually connected
  - local equals remains distinct from model ask and Mathics evaluate
  - invalid input reports through the result status
```

```mcel-region
id: calculator.region.expression-display
app: calculator
status: specified
region: expression-input-display
role: input-display
responsibility: >
  Show the current arithmetic expression as authoritative calculator input,
  separate from graph output, Mathics prompts, and model prose.
layout_zone: primary
object: ArithmeticExpression
contains:
  - calculator-display
  - normalized arithmetic expression
layout_laws:
  - represents the current arithmetic input
  - does not display model prose
  - remains readable when the keypad or helper panels expand
```

```mcel-region
id: calculator.region.keypad
app: calculator
status: specified
region: deterministic-input-grid
role: action-grid
responsibility: >
  Provide local digit, operator, edit, and equals actions that mutate only the
  current arithmetic expression and deterministic result state.
layout_zone: actions
object: ArithmeticExpression
contains:
  - digit-entry controls
  - operator-entry controls
  - clear and backspace controls
  - evaluate expression control
layout_laws:
  - digit and operator controls are grouped as local calculator actions
  - equals is the local arithmetic evaluator
  - clear/backspace mutate only the arithmetic expression
```

```mcel-region
id: calculator.region.result-status
app: calculator
status: specified
region: result-evidence-status
role: evidence-status
responsibility: >
  Show success, error, graph, and symbolic evaluation status near the calculator
  surface that produced the evidence.
layout_zone: evidence
object: CalculationResult
contains:
  - calculator-result
  - calculator-graph-status
  - Mathics evaluation status
layout_laws:
  - success and error are both visible result states
  - status remains near the surface that produced it
  - status text is not replaced by unrelated model prose
```

```mcel-region
id: calculator.region.graphing-panel
app: calculator
status: specified
region: graphing-workspace
role: primary-visual-output
responsibility: >
  Own graph expression entry, visible range controls, plotting actions, and
  graph-specific status for deterministic visualization.
layout_zone: primary
object: GraphSurface
contains:
  - graph expression input
  - x/y range inputs
  - graph canvas
  - graph draw/reset controls
  - scientific function keypad
layout_laws:
  - graph expression, range fields, and canvas remain a single unit
  - canvas owns drawing, not app-level scroll
  - graph status remains visible after draw or reset
```

```mcel-region
id: calculator.region.graph-canvas
app: calculator
status: specified
region: primary-visualization-canvas
role: canvas-output
responsibility: >
  Render deterministic graph output for the current expression or comparison
  scenario without becoming an editable source of truth.
layout_zone: primary
object: GraphSurface
contains:
  - calculator-graph-canvas
layout_laws:
  - renders the current graph expression and ranges
  - does not capture unrelated app interactions
  - exposes enough evidence for MCEL to classify it as a graph surface
```

```mcel-region
id: calculator.region.scientific-keypad
app: calculator
status: specified
region: scientific-function-input-grid
role: function-action-grid
responsibility: >
  Provide graph and scientific function tokens as local expression-building
  controls rather than hidden evaluation or model actions.
layout_zone: actions
object: GraphExpression
contains:
  - graph token controls
  - function template controls
  - graph draw/reset actions
layout_laws:
  - inserts graph tokens into the graph expression, not the arithmetic expression
  - function controls are local expression-construction actions
  - draw/reset remain distinct from model graph ask
```

```mcel-region
id: calculator.region.mathics-panel
app: calculator
status: specified
region: symbolic-evaluation-inspector
role: symbolic-inspector
responsibility: >
  Expose explicit symbolic-evaluation prompts, generated expressions, backend
  status, and results without replacing the local arithmetic answer.
layout_zone: inspector
object: SymbolicExpression
contains:
  - Mathics prompt
  - generated Mathics expression
  - evaluate Mathics action
  - symbolic output
  - examples
layout_laws:
  - symbolic evaluation is explicit
  - Mathics output does not replace local arithmetic result
  - diagnostics are shown as evidence, not hidden in the console
```

```mcel-region
id: calculator.region.qa-panel
app: calculator
status: specified
region: result-explanation-inspector
role: result-explainer
responsibility: >
  Let the user ask explanatory questions about current calculator evidence while
  keeping deterministic math output authoritative.
layout_zone: inspector
object: ResultQuestion
contains:
  - result question prompt
  - ask button
  - result answer output
layout_laws:
  - reads current calculator context
  - answers appear in the Q&A answer region
  - does not mutate calculator inputs by default
```

```mcel-region
id: calculator.region.chat-panel
app: calculator
status: specified
region: advanced-helper-companion
role: helper-notebook
responsibility: >
  Host optional calculator conversation support as an advanced companion that
  may explain or suggest but must not silently mutate results.
layout_zone: advanced
object: CalculatorConversation
contains:
  - embedded calculator chat notebook
  - calculator context bridge
layout_laws:
  - chat is secondary to the active calculation surface
  - chat context is scoped to the calculator session
  - chat does not become the primary source of calculator truth
```

## Semantic intents

The seven active declarations below match the canonical compiled intent IDs.
Renderer-local editing and reset are independently tested user operations, not
additional dispatch intents. All four former model-help workflows use the same
embedded Chat Console; consolidation does not remove their functional obligations.

```mcel-intent
id: calculator.intent.switch-mode
app: calculator
status: specified
intent: switch-mode
object: CalculationMode
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - requested mode is supported
produces:
  - active mode changes
  - visible compute surface updates
  - working input is preserved
evidence:
  - previous mode
  - next mode
  - preserved expression state
```

```mcel-intent
id: calculator.intent.evaluate
app: calculator
status: specified
intent: evaluate
object: ArithmeticExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - arithmetic expression is present
  - expression passes calculator grammar validation
produces:
  - numeric result or explicit validation error
  - invalid evaluation preserves the last valid result
evidence:
  - raw expression
  - normalized expression and parse status
  - result or error and completed receipt
```

```mcel-intent
id: calculator.intent.draw-graph
app: calculator
status: specified
intent: draw-graph
object: GraphExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - graph expression is present
  - axis ranges parse to finite bounds
produces:
  - graph redraw and visible status
  - range reset restores defaults and redraws the retained expression
evidence:
  - graph expression
  - x range
  - y range
  - sampled points and draw status
```

```mcel-intent
id: calculator.intent.edit-graph-expression
app: calculator
status: specified
intent: edit-graph-expression
object: GraphExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - graphing editor is mounted
  - edit belongs to the allowed graph editor grammar
produces:
  - token or template insertion, backspace or expression clear
  - updated expression and caret selection without implicit evaluation
evidence:
  - previous expression and selection
  - edited expression and selection
  - edit receipt
```

```mcel-intent
id: calculator.intent.evaluate-symbolic
app: calculator
status: specified
intent: evaluate-symbolic
object: SymbolicExpression
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: backend-boundary
risk: local-state
requires:
  - Mathics expression is non-empty
  - backend evaluator is available or can return diagnostics
produces:
  - Mathics output or error appears in the Mathics output region
evidence:
  - expression
  - timeout
  - result text
  - error and diagnostics when evaluation fails
```

```mcel-intent
id: calculator.intent.clear-symbolic
app: calculator
status: specified
intent: clear-symbolic
object: SymbolicExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - symbolic editor is mounted
produces:
  - symbolic expression is cleared
  - symbolic output returns to Mathics ready state
evidence:
  - previous expression and output
  - cleared expression and ready output
  - completed receipt
```

```mcel-intent
id: calculator.intent.calculator-chat
app: calculator
status: specified
intent: calculator-chat
object: CalculatorConversation
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: provider-boundary
risk: read-only
requires:
  - non-empty user prompt or result question
  - Calculator-scoped embedded Chat Console and current context snapshot
  - model provider available or explicit error returned
produces:
  - arithmetic expression suggestion with explicit user-controlled handoff
  - graph expression suggestion with explicit user-controlled handoff
  - Mathics expression suggestion for review without implicit evaluation
  - result explanation in notebook output without modifying computation state
  - no filesystem, Git, shell, package or publication mutation
evidence:
  - prompt and provider status
  - returned expression or explanation and context fields used
  - validation and separately authorized handoff effects
  - unchanged computation before handoff and for explanation-only requests
```

```mcel-requirement
id: calculator.arithmetic.keypad-and-clear
app: calculator
status: specified
type: execution-boundary
aspect: actions
object: ArithmeticExpression
requirement: >
  Native keypad input must support valid arithmetic tokens and clear without
  requiring separate enterToken or clearExpression dispatch intents.
acceptance:
  - Valid tokens update the expression without evaluation.
  - Clear resets the expression and result to the empty ready state.
  - Explicit equals submits the resulting expression to deterministic evaluation.
```

```mcel-requirement
id: calculator.graph.reset-and-clear
app: calculator
status: specified
type: execution-boundary
aspect: actions
object: GraphSurface
requirement: >
  Restore graph ranges and redraw without losing the authored expression.
  Clearing the expression is a separate explicit graph editor action.
acceptance:
  - Reset restores default x and y bounds and redraws the retained expression.
  - Expression clear removes the expression through the native graph editor.
  - The two controls remain distinct and neither calls a model provider.
```

### Historical intent migration

The former switchMode, enterToken, clearExpression, evaluateExpression,
drawGraph, resetGraph, askModelForExpression, askModelForGraphExpression,
askModelForMathicsExpression, evaluateMathics and askResultQuestion contract is
retained below for traceability. It is historical, not an additional active
intent inventory. The former graph reset combined expression and range reset;
the native range reset and explicit expression clear now divide that operation.
Provider transport is mocked in isolated tests; live availability is not inferred.


```yaml
id: calculator.intent.switch-mode
app: calculator
status: specified
intent: switchMode
object: CalculationMode
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - requested mode is supported
produces:
  - active mode changes
  - visible compute surface updates
evidence:
  - previous mode
  - next mode
  - preserved expression state
```

```yaml
id: calculator.intent.enter-token
app: calculator
status: specified
intent: enterToken
object: ArithmeticExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - token belongs to the arithmetic keypad grammar
produces:
  - arithmetic expression display updates
evidence:
  - token
  - previous expression
  - next expression
```

```yaml
id: calculator.intent.clear-expression
app: calculator
status: specified
intent: clearExpression
object: ArithmeticExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - arithmetic panel is mounted
produces:
  - arithmetic expression resets to empty or zero state
  - arithmetic result returns to a ready state
evidence:
  - previous expression
  - reset state
```

```yaml
id: calculator.intent.evaluate-expression
app: calculator
status: specified
intent: evaluateExpression
object: ArithmeticExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - arithmetic expression is present
  - expression passes calculator grammar validation
produces:
  - result status updates with numeric value or validation error
evidence:
  - raw expression
  - normalized expression
  - parse status
  - result or error
```

```yaml
id: calculator.intent.draw-graph
app: calculator
status: specified
intent: drawGraph
object: GraphExpression
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - graph expression is present
  - axis ranges parse to finite bounds
produces:
  - graph canvas redraws
  - graph status updates
evidence:
  - graph expression
  - x range
  - y range
  - draw status
```

```yaml
id: calculator.intent.reset-graph
app: calculator
status: specified
intent: resetGraph
object: GraphSurface
current_adapter_status: executable
target_adapter_status: executable
risk: read-only
requires:
  - graphing panel is mounted
produces:
  - graph expression and ranges return to default graphing state
  - graph canvas redraws or clears according to reset law
evidence:
  - previous graph settings
  - reset graph settings
```

```yaml
id: calculator.intent.ask-model-expression
app: calculator
status: specified
intent: askModelForExpression
object: ModelSuggestion
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: provider-boundary
risk: read-only
requires:
  - user supplied a word problem
  - model provider is available
produces:
  - suggested arithmetic expression is returned
  - arithmetic expression may be populated visibly
evidence:
  - user prompt
  - provider status
  - suggested expression
  - parse validation
```

```yaml
id: calculator.intent.ask-model-graph
app: calculator
status: specified
intent: askModelForGraphExpression
object: ModelSuggestion
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: provider-boundary
risk: read-only
requires:
  - user supplied a graph description
  - model provider is available
produces:
  - suggested graph expression is returned
  - graph expression may be populated visibly
evidence:
  - user prompt
  - provider status
  - suggested graph expression
  - graph grammar validation
```

```yaml
id: calculator.intent.ask-model-mathics
app: calculator
status: specified
intent: askModelForMathicsExpression
object: ModelSuggestion
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: provider-boundary
risk: read-only
requires:
  - user supplied a symbolic request
  - model provider is available
produces:
  - suggested Mathics expression is returned
  - Mathics expression is populated visibly
evidence:
  - user prompt
  - returned Mathics expression
  - provider status
  - no arithmetic, graph, file, Git, shell, package, or publish mutation
```

```yaml
id: calculator.intent.evaluate-mathics
app: calculator
status: specified
intent: evaluateMathics
object: SymbolicExpression
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: backend-boundary
risk: local-state
requires:
  - Mathics expression is non-empty
  - backend evaluator is available or can return diagnostics
produces:
  - Mathics output or error appears in the Mathics output region
evidence:
  - expression
  - timeout
  - result text
  - error and diagnostics when evaluation fails
```

```yaml
id: calculator.intent.ask-qa
app: calculator
status: specified
intent: askResultQuestion
object: ResultQuestion
current_adapter_status: executable
target_adapter_status: executable
adapter_boundary: provider-boundary
risk: read-only
requires:
  - user supplied a non-empty question
  - calculator context snapshot is available
produces:
  - answer appears in the Q&A answer region
evidence:
  - question
  - context fields used
  - provider status
  - answer or error
```


## Acceptance and findings

```mcel-acceptance
id: calculator.acceptance.full-semantic-runtime
app: calculator
status: specified
target: native-full-application-semantic-readiness
requires:
  - Calculator's canonical DSL and normalized IR provide semantic authority for exactly seven native intents.
  - The mounted native runtime refuses silent fallback and classifies all local, model-provider, Mathics, and Q&A effects.
  - Mode, expression, result, graph expression/range, Mathics context, and result Q&A context are declared and observable within their appropriate local or provider boundaries.
  - Independent browser observations verify all seven bindings, native keypad entry and clear, graph range reset and separate expression clear, and all four model-help workflows with explicit handoff and closed effect accounting.
  - The existing JavaScript arithmetic core is invoked through the read-only MCEL AI tool intent and returns a verifiable result without shell execution.
  - Isolated native effect coverage is not live provider, installed-runtime or repository-wide release certification.
```

```mcel-acceptance
id: calculator.acceptance.layout-inference
app: calculator
status: specified
target: mcel-lab-semantic-layout-inference
requires:
  - MCEL Lab classifies Calculator's mode toolbar, keypad, output/status, graphing surface/canvas, Mathics, result Q&A, and chat context with proper control and helper boundaries.
  - Graph canvas is classified as canvas-output/graph-surface and local keypad operations are classified as safe inspect-only actions.
  - Model requests and Mathics evaluation are classified as explicit analysis/backend boundaries rather than safe local computation.
  - The common MCEL semantic layout planner infers arrangements from declarative regions and constraints without application-name branches.
  - Independent browser observation verifies that basic/graphing mode and viewport changes preserve the active primary computation surface without overlaps or horizontal overflow.
```

```mcel-acceptance
id: calculator.acceptance.no-hidden-mutation
app: calculator
status: specified
target: safety
requires:
  - Basic evaluate does not use model provider calls.
  - Graph draw does not use model provider calls.
  - Model ask does not write files or push remotes.
  - Mathics evaluate does not present itself as terminal execution.
  - Calculator actions do not create Git commits or revision checkpoints.
```

```mcel-finding
id: calculator.finding.no-domain-adapter
app: calculator
status: verified
aspect: semantic-runtime
severity: medium
problem: >
  The earlier Calculator runtime had a domain-ready planner entry and domain pack
  but no dedicated adapter registered with the MCEL domain-adapter registry.
desired_behavior: >
  Keep the canonical native Calculator binding lane-explicit, receipt-backed,
  and fully classified so the truth gate can verify fullApplicationSemanticReady
  without allowing hidden mutation or lane fallback.
source_candidates:
  - main_computer/web/applications/scripts/calculator.js
  - main_computer/web/applications/scripts/mcel-calculator-expanded-port.js
  - main_computer/mcel_truth_audit.py
required_checks:
  - native binding proof reports runtimeCoreReady
  - fullApplicationSemanticReady requires independently verified coverage of all native intents
  - evaluate and draw-graph receipts include input and result evidence
```

```mcel-finding
id: calculator.finding.parser-eval-boundary
app: calculator
status: open
aspect: compute
severity: medium
problem: >
  The current arithmetic evaluation path normalizes allowed characters before
  evaluation, but the requirements should push the target toward a parser-owned
  calculator grammar rather than general JavaScript expression execution.
desired_behavior: >
  Expose a parser/validator result through the future Calculator semantic
  adapter so MCEL can prove which grammar was accepted and why unsafe tokens
  cannot execute.
source_candidates:
  - main_computer/web/applications/scripts/calculator.js
required_checks:
  - unsupported identifiers are rejected
  - finite-result checks remain visible
  - normalized expression is recorded in the receipt
```

```mcel-finding
id: calculator.finding.layout-ownership-to-extract
app: calculator
status: open
aspect: layout
severity: low
problem: >
  Calculator is visually rich enough to teach MCEL layout ownership, but the
  region language is still embedded in DOM conventions and documentation rather
  than a parsed shared layout grammar.
desired_behavior: >
  Use Calculator as a small app to extract common MCEL layout roles: mode
  toolbar, primary work surface, action grid, canvas output, evidence status,
  inspector/helper panel, and advanced/notebook helper.
source_candidates:
  - pretty_docs/mcel-calculator-requirements.md
  - main_computer/web/applications/apps/calculator.html
  - main_computer/web/applications/styles/calculator.css
required_checks:
  - MCEL Lab selects calculator controls and reports their inferred region
  - Graph canvas is not treated like a normal form field
  - Chat/helper panel is not treated as the calculator source of truth
```


## Runtime diagnosis contract

```mcel-runtime-check
id: calculator.runtime-check.default-primary-workspace
app: calculator
status: specified
mode: default
contract: calculator.contract.default.app-health
check: primary-surface
severity: critical
primary_surface_id: calculator.surface.workspace
host_selector: ".calculator-workspace"
editor_selector: ".calculator-workspace"
min_width: 420
min_height: 320
observes:
  - ".calculator-workspace"
expects:
  - Calculator workspace is visible and large enough for the active mode.
  - The primary calculator surface is not collapsed by surrounding app chrome.
failure_message: Calculator default mode must expose a usable workspace.
next_probe: layout.ownerProbe
source_binding: calculator.binding.route-and-ui
test_binding: calculator.test.route-checks
```

```mcel-runtime-check
id: calculator.runtime-check.default-required-regions
app: calculator
status: specified
mode: default
contract: calculator.contract.default.app-health
check: required-regions-visible
severity: critical
observes:
  - "#calculator-app"
  - ".calculator-shell"
  - ".calculator-mode-switch"
  - ".calculator-workspace"
  - "#calculator-display"
required_regions:
  - calculator.region.root | #calculator-app | Calculator app root
  - calculator.region.shell | .calculator-shell | Calculator shell
  - calculator.region.mode-switch | .calculator-mode-switch | Calculator mode switch
  - calculator.region.workspace | .calculator-workspace | Calculator workspace
  - calculator.region.display | #calculator-display | Calculator display
expects:
  - Calculator app root is visible.
  - Mode switch remains visible.
  - Calculator workspace and display remain visible.
failure_message: Calculator default mode must preserve root, controls, workspace, and display.
next_probe: layout.baseline
source_binding: calculator.binding.route-and-ui
test_binding: calculator.test.route-checks
```

```mcel-runtime-check
id: calculator.runtime-check.default-overlay-policy
app: calculator
status: specified
mode: default
contract: calculator.contract.default.app-health
check: overlay-policy
severity: warning
observes:
  - "#mc-widget-editor-root"
  - "[data-mcel-proof-surface]"
  - ".floating-tab"
  - ".side-tab"
expects:
  - MCEL/widget/proof overlays are not visible while the calculator is in default mode.
forbids:
  - shared.overlay.widget-editor | #mc-widget-editor-root | Widget editor overlay
  - shared.overlay.proof-surface | [data-mcel-proof-surface] | MCEL proof surface
  - shared.overlay.floating-tab | .floating-tab, .side-tab | Floating diagnostic tab
failure_message: Calculator default mode should not be covered by diagnostic overlays.
next_probe: overlay.detector
source_binding: calculator.binding.route-and-ui
test_binding: calculator.test.route-checks
```
