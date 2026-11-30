from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from main_computer.mcel_node_runtime import resolve_node_executable


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "main_computer" / "web" / "applications" / "scripts"
CORE = SCRIPTS / "calculator-core.js"
VIEW_MODEL = SCRIPTS / "calculator-view-model.js"
CAPABILITIES = SCRIPTS / "calculator-capabilities.js"
CALCULATOR = SCRIPTS / "calculator.js"
SHELL = ROOT / "main_computer" / "web" / "applications.html"
BLUEPRINTS = SCRIPTS / "mcel-app-blueprints-core.js"


def run_node_json(body: str) -> dict:
    node = resolve_node_executable()
    if not node:
        pytest.skip("node is unavailable; Calculator deterministic-core tests cannot run")
    script = textwrap.dedent(
        f"""
        const core = require({json.dumps(str(CORE))});
        const viewModel = require({json.dumps(str(VIEW_MODEL))});
        {body}
        """
    )
    completed = subprocess.run(
        [node, "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def run_node_json_with_calculator_modules(body: str) -> dict:
    node = resolve_node_executable()
    if not node:
        pytest.skip("node is unavailable; Calculator module tests cannot run")
    script = textwrap.dedent(
        f"""
        const core = require({json.dumps(str(CORE))});
        const viewModel = require({json.dumps(str(VIEW_MODEL))});
        const capabilities = require({json.dumps(str(CAPABILITIES))});
        {body}
        """
    )
    completed = subprocess.run(
        [node, "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_calculator_shared_canonical_assets():
    from main_computer.mcel_calculator_expanded_host import ASSETS
    for path in (CORE, VIEW_MODEL, CAPABILITIES):
        relative = path.relative_to(ROOT).as_posix()
        assert path.exists() and relative in ASSETS and relative in BLUEPRINTS.read_text()
    assert "<!-- @include applications/scripts/calculator.js -->" not in SHELL.read_text()
    assert not CALCULATOR.exists()


def test_calculator_runtime_delegates_local_math_to_core_and_capabilities_to_bridge():
    port = (SCRIPTS / "mcel-calculator-expanded-port.js").read_text()
    assert "core.evaluateCalculatorExpression(a.expression)" in port
    assert "core.sampleCalculatorGraphExpression(a.expression" in port
    assert "services.evaluateMathics(a.expression" in port
    assert "if(!permitted(req))" in port
    for path in (CORE, VIEW_MODEL, CAPABILITIES):
        source = path.read_text()
        assert "new Function" not in source and "eval(" not in source


def test_calculator_view_model_owns_mode_switch_contract() -> None:
    result = run_node_json(
        """
        const graphing = viewModel.buildCalculatorModeSwitchViewModel("graphing", {
          expression: "2+2",
          graphExpression: "sin(x)"
        });
        const basic = viewModel.buildCalculatorModeSwitchViewModel("basic", {
          expression: "3*7",
          graphExpression: "cos(x)"
        });
        const invalid = viewModel.buildCalculatorModeSwitchViewModel("unknown", {
          expression: "5",
          graphExpression: "x"
        });
        process.stdout.write(JSON.stringify({graphing, basic, invalid}));
        """
    )

    assert result["graphing"] == {
        "ok": True,
        "mode": "graphing",
        "graphing": True,
        "statusText": "ready",
        "buttons": {"basicActive": False, "graphingActive": True},
        "shell": {"graphingActive": True, "chatDocked": True, "chatActive": False},
        "panels": {
            "basicHidden": False,
            "graphingHidden": False,
            "mathicsHidden": False,
            "chatHidden": False,
        },
        "focusTarget": "graphExpression",
        "shouldDrawGraph": True,
        "shouldMountChat": True,
        "runtimeResult": {
            "ok": True,
            "mode": "graphing",
            "expression": "2+2",
            "graphExpression": "sin(x)",
            "statusText": "ready",
        },
    }
    assert result["basic"] == {
        "ok": True,
        "mode": "basic",
        "graphing": False,
        "statusText": "ready",
        "buttons": {"basicActive": True, "graphingActive": False},
        "shell": {"graphingActive": False, "chatDocked": True, "chatActive": False},
        "panels": {
            "basicHidden": False,
            "graphingHidden": True,
            "mathicsHidden": True,
            "chatHidden": False,
        },
        "focusTarget": "display",
        "shouldDrawGraph": False,
        "shouldMountChat": True,
        "runtimeResult": {
            "ok": True,
            "mode": "basic",
            "expression": "3*7",
            "graphExpression": "cos(x)",
            "statusText": "ready",
        },
    }
    assert result["invalid"]["mode"] == "basic"
    assert result["invalid"]["graphing"] is False



def test_calculator_view_model_owns_session_and_result_qa_context_shapes() -> None:
    result = run_node_json(
        """
        const session = viewModel.buildCalculatorSessionContextSnapshot({
          activeMode: "scientific-graphing",
          arithmeticExpression: "2+2",
          arithmeticResult: "4",
          arithmeticPrompt: "two plus two",
          graphExpression: "sin(x)",
          graphXMin: "-10",
          graphXMax: "10",
          graphYMin: "-5",
          graphYMax: "5",
          graphStatus: "graphed sin(x)",
          mathicsPrompt: "factor",
          mathicsExpression: "Factor[x^2-1]",
          mathicsResult: "(x - 1)(x + 1)",
          mathicsStatus: "Mathics result ready",
          qaPrompt: "why?",
          qaStatus: "result Q&A answered"
        });
        const qa = viewModel.buildCalculatorResultQaContext({
          arithmeticExpression: "2+2",
          arithmeticResult: "4",
          graphExpression: "sin(x)",
          graphStatus: "graphed sin(x)",
          graphXMin: "-10",
          graphXMax: "10",
          graphYMin: "-5",
          graphYMax: "5",
          mathicsExpression: "Factor[x^2-1]",
          mathicsOutput: "(x - 1)(x + 1)"
        });
        process.stdout.write(JSON.stringify({session, qa}));
        """
    )

    assert result["session"] == {
        "app": "calculator",
        "target_kind": "calculator-session",
        "target_id": "calculator",
        "active_mode": "scientific-graphing",
        "arithmetic": {
            "expression": "2+2",
            "result": "4",
            "prompt": "two plus two",
        },
        "graph": {
            "expression": "sin(x)",
            "x_min": "-10",
            "x_max": "10",
            "y_min": "-5",
            "y_max": "5",
            "status": "graphed sin(x)",
        },
        "mathics": {
            "prompt": "factor",
            "expression": "Factor[x^2-1]",
            "result": "(x - 1)(x + 1)",
            "status": "Mathics result ready",
        },
        "qa": {
            "prompt": "why?",
            "status": "result Q&A answered",
        },
        "allowed_tools": ["arithmetic", "scientific-graphing", "mathics", "calculator-qa"],
    }
    assert result["qa"] == {
        "basic_expression": "2+2",
        "basic_result": "4",
        "graph_expression": "sin(x)",
        "graph_status": "graphed sin(x)",
        "graph_range": {
            "x_min": "-10",
            "x_max": "10",
            "y_min": "-5",
            "y_max": "5",
        },
        "mathics_expression": "Factor[x^2-1]",
        "mathics_output": "(x - 1)(x + 1)",
    }


def test_calculator_view_model_owns_result_qa_answer_view_models() -> None:
    result = run_node_json(
        """
        const pending = viewModel.buildCalculatorResultQaPendingViewModel();
        const answer = viewModel.buildCalculatorResultQaAnswerViewModel(
          "Why is the graph flat?",
          {answer: "Because y is constant."}
        );
        const emptyAnswer = viewModel.buildCalculatorResultQaAnswerViewModel("Explain", {});
        const error = viewModel.buildCalculatorResultQaErrorViewModel("Explain", new Error("provider offline"));
        process.stdout.write(JSON.stringify({pending, answer, emptyAnswer, error}));
        """
    )

    assert result["pending"] == {
        "qaStatusText": "asking model about results",
        "answerText": "Asking about the current calculator context...",
        "answerState": "ready",
    }
    assert result["answer"] == {
        "ok": True,
        "question": "Why is the graph flat?",
        "answer": "Because y is constant.",
        "qaStatusText": "result Q&A answered",
        "answerText": "Because y is constant.",
        "answerState": "ready",
        "runtimeResult": {
            "ok": True,
            "question": "Why is the graph flat?",
            "answer": "Because y is constant.",
            "statusText": "ready",
        },
    }
    assert result["emptyAnswer"]["answer"] == "(no answer returned)"
    assert result["emptyAnswer"]["answerText"] == "(no answer returned)"
    assert result["error"] == {
        "ok": False,
        "question": "Explain",
        "qaStatusText": "provider offline",
        "answerText": "provider offline",
        "answerState": "error",
        "runtimeResult": {
            "ok": False,
            "question": "Explain",
            "code": "result-qa-failed",
            "error": "provider offline",
            "statusText": "error",
        },
    }


def test_calculator_view_model_owns_mathics_panel_view_models() -> None:
    result = run_node_json(
        """
        const model = viewModel.buildCalculatorMathicsModelViewModel({expression: "Factor[x^2-1]"});
        const modelError = viewModel.buildCalculatorMathicsModelErrorViewModel(new Error("provider unavailable"));
        const pending = viewModel.buildCalculatorMathicsEvaluationPendingViewModel();
        const evaluation = viewModel.buildCalculatorMathicsEvaluationViewModel("  Factor[x^2-1]  ", {output: "(x - 1)(x + 1)"});
        const emptyEvaluation = viewModel.buildCalculatorMathicsEvaluationViewModel("N[Pi]", {});
        const evaluationError = viewModel.buildCalculatorMathicsEvaluationErrorViewModel("Factor[x]", new Error("Mathics unavailable"));
        const cleared = viewModel.buildCalculatorMathicsClearViewModel();
        process.stdout.write(JSON.stringify({
          model,
          modelError,
          pending,
          evaluation,
          emptyEvaluation,
          evaluationError,
          cleared
        }));
        """
    )

    assert result["model"] == {
        "ok": True,
        "expression": "Factor[x^2-1]",
        "expressionText": "Factor[x^2-1]",
        "modelStatusText": "mathics expression: Factor[x^2-1]",
        "focusExpression": True,
        "runtimeResult": {
            "ok": True,
            "expression": "Factor[x^2-1]",
        },
    }
    assert result["modelError"] == {
        "ok": False,
        "modelStatusText": "provider unavailable",
        "runtimeResult": {
            "ok": False,
            "code": "provider-request-failed",
            "error": "provider unavailable",
        },
    }
    assert result["pending"] == {
        "evaluationStatusText": "evaluating Mathics expression",
        "outputText": "Evaluating...",
        "outputState": "ready",
    }
    assert result["evaluation"] == {
        "ok": True,
        "expression": "Factor[x^2-1]",
        "output": "(x - 1)(x + 1)",
        "evaluationStatusText": "Mathics result ready",
        "outputText": "(x - 1)(x + 1)",
        "outputState": "ready",
        "runtimeResult": {
            "ok": True,
            "expression": "Factor[x^2-1]",
            "output": "(x - 1)(x + 1)",
            "statusText": "ready",
        },
    }
    assert result["emptyEvaluation"]["output"] == "(no result)"
    assert result["emptyEvaluation"]["outputText"] == "(no result)"
    assert result["evaluationError"] == {
        "ok": False,
        "expression": "Factor[x]",
        "evaluationStatusText": "Mathics unavailable",
        "outputText": "Mathics unavailable",
        "outputState": "error",
        "runtimeResult": {
            "ok": False,
            "expression": "Factor[x]",
            "code": "mathics-evaluation-failed",
            "error": "Mathics unavailable",
            "statusText": "error",
        },
    }
    assert result["cleared"] == {
        "expressionText": "",
        "outputText": "Mathics ready.",
        "outputState": "ready",
        "evaluationStatusText": "mathics evaluation ready",
        "focusExpression": True,
    }


def test_calculator_view_model_owns_model_assisted_expression_view_models() -> None:
    result = run_node_json(
        """
        const arithmetic = viewModel.buildCalculatorAssistedExpressionViewModel(
          "arithmetic",
          {content: "Use this calculator expression: 12 x 3"}
        );
        const graph = viewModel.buildCalculatorAssistedExpressionViewModel(
          "graph",
          {content: "f(x) = sin(x) + x^2"}
        );
        const missingGraph = viewModel.buildCalculatorAssistedExpressionViewModel(
          "graph",
          {content: "Please call window.alert(secret)"}
        );
        const arithmeticError = viewModel.buildCalculatorAssistedExpressionErrorViewModel(
          "arithmetic",
          new Error("provider offline")
        );
        process.stdout.write(JSON.stringify({
          arithmetic,
          graph,
          missingGraph,
          arithmeticError
        }));
        """
    )

    assert result["arithmetic"] == {
        "ok": True,
        "kind": "arithmetic",
        "target": "arithmeticExpression",
        "expression": "12 * 3",
        "expressionText": "12 * 3",
        "statusText": "model expression: 12 * 3",
        "runtimeResult": {
            "ok": True,
            "kind": "arithmetic",
            "expression": "12 * 3",
            "statusText": "model expression: 12 * 3",
        },
    }
    assert result["graph"] == {
        "ok": True,
        "kind": "graph",
        "target": "graphExpression",
        "expression": "sin(x)+x^2",
        "expressionText": "sin(x)+x^2",
        "statusText": "f(x): sin(x)+x^2",
        "runtimeResult": {
            "ok": True,
            "kind": "graph",
            "expression": "sin(x)+x^2",
            "statusText": "f(x): sin(x)+x^2",
        },
    }
    assert result["missingGraph"]["ok"] is False
    assert result["missingGraph"]["kind"] == "graph"
    assert result["missingGraph"]["target"] == "graphExpression"
    assert result["missingGraph"]["statusText"] == "no graph expression returned"
    assert result["missingGraph"]["runtimeResult"] == {
        "ok": False,
        "code": "provider-request-failed",
        "error": "no graph expression returned",
    }
    assert result["arithmeticError"] == {
        "ok": False,
        "kind": "arithmetic",
        "target": "arithmeticExpression",
        "statusText": "provider offline",
        "runtimeResult": {
            "ok": False,
            "code": "provider-request-failed",
            "error": "provider offline",
        },
    }


def test_calculator_capability_bridge_owns_provider_and_backend_requests() -> None:
    result = run_node_json_with_calculator_modules(
        """
        const requests = [];
        const fetcher = async (path, options) => {
          requests.push({path, body: JSON.parse(options.body)});
          if (path === "/api/chat") return {ok: true, json: async () => ({content: "2+2"})};
          if (path.endsWith("/mathics/ask")) return {ok: true, json: async () => ({ok: true, expression: "Factor[x^2-1]"})};
          if (path.endsWith("/mathics/evaluate")) return {ok: true, json: async () => ({ok: true, result_text: "(x - 1)(x + 1)"})};
          if (path.endsWith("/qa")) return {ok: true, json: async () => ({ok: true, answer: "The result is 4."})};
          return {ok: false, json: async () => ({error: "unexpected path"})};
        };
        Promise.all([
          capabilities.askArithmeticModel("two plus two", {fetcher}),
          capabilities.askGraphModel("draw sine", {fetcher}),
          capabilities.askMathicsModel("factor", {fetcher}),
          capabilities.evaluateMathics("Factor[x^2-1]", {fetcher}),
          capabilities.askResultQuestion("what happened?", {result: "4"}, {fetcher})
        ]).then((responses) => {
          process.stdout.write(JSON.stringify({
            schema: capabilities.schema,
            responses,
            requests
          }));
        }).catch((error) => {
          process.stdout.write(JSON.stringify({error: error.message, requests}));
        });
        """
    )

    assert result.get("error") is None
    assert result["schema"] == "main-computer-calculator-capabilities-v1"
    assert [request["path"] for request in result["requests"]] == [
        "/api/chat",
        "/api/chat",
        "/api/applications/calculator/mathics/ask",
        "/api/applications/calculator/mathics/evaluate",
        "/api/applications/calculator/qa",
    ]
    assert "Translate this calculator word problem" in result["requests"][0]["body"]["prompt"]
    assert "Translate this graphing calculator request" in result["requests"][1]["body"]["prompt"]
    assert result["responses"][0]["content"] == "2+2"
    assert result["responses"][2]["expression"] == "Factor[x^2-1]"
    assert result["responses"][3]["output"] == "(x - 1)(x + 1)"
    assert result["responses"][4]["answer"] == "The result is 4."



def test_calculator_core_owns_display_entry_state_transitions() -> None:
    result = run_node_json(
        """
        const transitions = {
          enterDigitFromZero: core.appendCalculatorDisplayToken("0", "7"),
          enterOperatorAfterDigit: core.appendCalculatorDisplayToken("7", "+"),
          clear: core.clearCalculatorDisplayExpression(),
          backspaceToDigit: core.backspaceCalculatorDisplayExpression("123"),
          backspaceToZero: core.backspaceCalculatorDisplayExpression("7"),
          backspaceEmpty: core.backspaceCalculatorDisplayExpression("")
        };
        process.stdout.write(JSON.stringify(transitions));
        """
    )

    assert result["enterDigitFromZero"]["expression"] == "7"
    assert result["enterDigitFromZero"]["result"] == "ready"
    assert result["enterDigitFromZero"]["statusText"] == "ready"
    assert result["enterOperatorAfterDigit"]["expression"] == "7+"
    assert result["clear"]["expression"] == "0"
    assert result["backspaceToDigit"]["expression"] == "12"
    assert result["backspaceToZero"]["expression"] == "0"
    assert result["backspaceEmpty"]["expression"] == "0"

def test_calculator_view_model_owns_result_status_view_models() -> None:
    result = run_node_json(
        """
        const success = viewModel.buildCalculatorVisibleResultModel(
          core.evaluateCalculatorArithmeticExpression("2+3*4")
        );
        const invalid = viewModel.buildCalculatorVisibleResultModel(
          core.evaluateCalculatorArithmeticExpression("2+")
        );
        const blank = viewModel.buildCalculatorVisibleResultModel(
          core.evaluateCalculatorArithmeticExpression("")
        );
        process.stdout.write(JSON.stringify({
          success,
          invalid,
          blank,
          classes: {
            success: viewModel.classifyCalculatorRuntimeResult(success.runtimeResult),
            invalid: viewModel.classifyCalculatorRuntimeResult(invalid.runtimeResult),
            blank: viewModel.classifyCalculatorRuntimeResult(blank.runtimeResult)
          },
          messages: {
            success: viewModel.buildCalculatorStatusMessage(success.runtimeResult),
            invalid: viewModel.buildCalculatorStatusMessage(invalid.runtimeResult),
            blank: viewModel.buildCalculatorStatusMessage(blank.runtimeResult)
          },
          normalized: {
            success: viewModel.normalizeCalculatorResult(success.runtimeResult),
            invalid: viewModel.normalizeCalculatorResult(invalid.runtimeResult),
            blank: viewModel.normalizeCalculatorResult(blank.runtimeResult)
          }
        }));
        """
    )

    assert result["success"]["displayExpression"] == "14"
    assert result["success"]["resultText"] == "14"
    assert result["success"]["statusText"] == "ready"
    assert result["success"]["runtimeResult"]["ok"] is True
    assert result["success"]["runtimeResult"]["result"] == "14"
    assert result["success"]["runtimeResult"]["code"] == ""

    assert result["invalid"]["displayExpression"] == "2+"
    assert result["invalid"]["resultText"] == "incomplete expression"
    assert result["invalid"]["statusText"] == "error"
    assert result["invalid"]["runtimeResult"]["ok"] is False
    assert result["invalid"]["runtimeResult"]["code"] == "expression-invalid"
    assert result["invalid"]["runtimeResult"]["parserCode"] == "incomplete-expression"

    assert result["blank"]["displayExpression"] == "0"
    assert result["blank"]["resultText"] == "ready"
    assert result["blank"]["statusText"] == "ready"
    assert result["blank"]["runtimeResult"] == {
        "ok": False,
        "expression": "",
        "result": "ready",
        "code": "expression-required",
        "error": "enter an expression",
    }

    assert result["classes"] == {
        "success": "ready",
        "invalid": "error",
        "blank": "expression-required",
    }
    assert result["messages"] == {
        "success": "14",
        "invalid": "incomplete expression",
        "blank": "ready",
    }
    assert result["normalized"]["success"]["result"] == "14"
    assert result["normalized"]["invalid"]["statusText"] == "error"
    assert result["normalized"]["blank"]["code"] == "expression-required"



def test_calculator_core_owns_graph_expression_edit_state_transitions() -> None:
    result = run_node_json(
        """
        const transitions = {
          insertAtCaret: core.insertCalculatorGraphText("sin()", "x", 4, 4, 0),
          insertTemplate: core.insertCalculatorGraphText("", "sin()", 0, 0, 1),
          replaceSelection: core.insertCalculatorGraphText("sin(x)", "cos", 0, 3, 0),
          clear: core.clearCalculatorGraphExpression(),
          backspaceSelection: core.backspaceCalculatorGraphExpression("sin(x)", 0, 3),
          backspaceCaret: core.backspaceCalculatorGraphExpression("sin(x)", 4, 4),
          backspaceStart: core.backspaceCalculatorGraphExpression("sin(x)", 0, 0)
        };
        process.stdout.write(JSON.stringify(transitions));
        """
    )

    assert result["insertAtCaret"]["expression"] == "sin(x)"
    assert result["insertAtCaret"]["selectionStart"] == 5
    assert result["insertTemplate"]["expression"] == "sin()"
    assert result["insertTemplate"]["selectionStart"] == 4
    assert result["replaceSelection"]["expression"] == "cos(x)"
    assert result["replaceSelection"]["selectionStart"] == 3
    assert result["clear"]["expression"] == ""
    assert result["clear"]["selectionStart"] == 0
    assert result["backspaceSelection"]["expression"] == "(x)"
    assert result["backspaceSelection"]["selectionStart"] == 0
    assert result["backspaceCaret"]["expression"] == "sinx)"
    assert result["backspaceCaret"]["selectionStart"] == 3
    assert result["backspaceStart"]["expression"] == "sin(x)"
    assert result["backspaceStart"]["selectionStart"] == 0


def test_calculator_core_owns_graph_range_validation_and_sampling() -> None:
    result = run_node_json(
        """
        const plot = core.sampleCalculatorGraphExpression("x", {xMin: -1, xMax: 1, yMin: -1, yMax: 1}, 4);
        let invalidRange = "";
        try {
          core.sampleCalculatorGraphExpression("x", {xMin: 1, xMax: -1, yMin: -1, yMax: 1}, 4);
        } catch (error) {
          invalidRange = error.message;
        }
        let invalidExpression = "";
        try {
          core.sampleCalculatorGraphExpression("process.exit()", {xMin: -1, xMax: 1, yMin: -1, yMax: 1}, 4);
        } catch (error) {
          invalidExpression = error.message;
        }
        process.stdout.write(JSON.stringify({plot, invalidRange, invalidExpression}));
        """
    )

    assert result["plot"]["ok"] is True
    assert result["plot"]["expression"] == "x"
    assert result["plot"]["range"] == {"xMin": -1, "xMax": 1, "yMin": -1, "yMax": 1}
    assert result["plot"]["width"] == 4
    assert result["plot"]["finiteCount"] == 5
    assert len(result["plot"]["samples"]) == 5
    assert result["plot"]["samples"][0]["px"] == 0
    assert result["plot"]["samples"][0]["x"] == -1
    assert result["plot"]["samples"][0]["y"] == -1
    assert result["plot"]["samples"][0]["visible"] is True
    assert result["plot"]["samples"][-1]["px"] == 4
    assert result["plot"]["samples"][-1]["x"] == 1
    assert result["plot"]["samples"][-1]["y"] == 1
    assert result["plot"]["samples"][-1]["visible"] is True
    assert result["invalidRange"] == "x min must be less than x max"
    assert "unsupported token" in result["invalidExpression"].lower()


def test_calculator_view_model_owns_graph_render_models() -> None:
    result = run_node_json(
        """
        const success = viewModel.buildCalculatorGraphRenderModel(
          "x",
          {xMin: -1, xMax: 1, yMin: -1, yMax: 1},
          {width: 4, height: 4}
        );
        const invalidRange = viewModel.buildCalculatorGraphRenderModel(
          "x",
          {xMin: 1, xMax: -1, yMin: -1, yMax: 1},
          {width: 4, height: 4}
        );
        const invalidExpression = viewModel.buildCalculatorGraphRenderModel(
          "process.exit()",
          {xMin: -1, xMax: 1, yMin: -1, yMax: 1},
          {width: 4, height: 4}
        );
        process.stdout.write(JSON.stringify({success, invalidRange, invalidExpression}));
        """
    )

    assert result["success"]["ok"] is True
    assert result["success"]["expression"] == "x"
    assert result["success"]["statusText"] == "graphed x | 5 visible samples"
    assert result["success"]["finiteCount"] == 5
    assert result["success"]["range"] == {"xMin": -1, "xMax": 1, "yMin": -1, "yMax": 1}
    assert len(result["success"]["gridLines"]) == 22
    assert result["success"]["axisLines"] == [
        {"x1": 2, "y1": 0, "x2": 2, "y2": 4},
        {"x1": 0, "y1": 2, "x2": 4, "y2": 2},
    ]
    assert len(result["success"]["curveSegments"]) == 1
    assert result["success"]["curveSegments"][0][0] == {"x": 0, "y": 4}
    assert result["success"]["curveSegments"][0][-1] == {"x": 4, "y": 0}
    assert result["success"]["runtimeResult"] == {
        "ok": True,
        "expression": "x",
        "range": {"xMin": -1, "xMax": 1, "yMin": -1, "yMax": 1},
        "finiteCount": 5,
        "statusText": "graphed x | 5 visible samples",
    }

    assert result["invalidRange"]["ok"] is False
    assert result["invalidRange"]["errorLabel"] == "Graph error"
    assert result["invalidRange"]["runtimeResult"]["code"] == "graph-range-invalid"
    assert result["invalidRange"]["runtimeResult"]["statusText"] == "graph error: x min must be less than x max"

    assert result["invalidExpression"]["ok"] is False
    assert result["invalidExpression"]["runtimeResult"]["code"] == "graph-expression-required"
    assert "unsupported token" in result["invalidExpression"]["runtimeResult"]["error"].lower()



def test_arithmetic_parser_preserves_calculator_precedence_and_evidence() -> None:
    result = run_node_json(
        """
        const expressions = {
          addition: core.evaluateCalculatorArithmeticExpression("2+2"),
          precedence: core.evaluateCalculatorArithmeticExpression("2+3*4"),
          grouping: core.evaluateCalculatorArithmeticExpression("(2+3)*4"),
          unary: core.evaluateCalculatorArithmeticExpression("-2*3"),
          modulo: core.evaluateCalculatorArithmeticExpression("5%2"),
          multiplyAlias: core.evaluateCalculatorArithmeticExpression("2 x 3"),
          decimal: core.evaluateCalculatorArithmeticExpression(".5+1.25")
        };
        process.stdout.write(JSON.stringify({
          schema: core.schema,
          grammar: core.arithmeticGrammar,
          expressions
        }));
        """
    )

    assert result["schema"] == "main-computer-calculator-core-v1"
    assert result["grammar"] == "calculator-arithmetic-expression-v1"
    expected = {
        "addition": 4,
        "precedence": 14,
        "grouping": 20,
        "unary": -6,
        "modulo": 1,
        "multiplyAlias": 6,
        "decimal": 1.75,
    }
    for name, value in expected.items():
        evaluation = result["expressions"][name]
        assert evaluation["ok"] is True
        assert evaluation["parseStatus"] == "valid"
        assert evaluation["grammar"] == "calculator-arithmetic-expression-v1"
        assert evaluation["parserCode"] == ""
        assert evaluation["tokenCount"] > 0
        assert evaluation["value"] == value

    assert result["expressions"]["multiplyAlias"]["rawExpression"] == "2 x 3"
    assert result["expressions"]["multiplyAlias"]["normalizedExpression"] == "2*3"



def test_unit_expression_slice_adds_deterministic_units_without_eval() -> None:
    result = run_node_json(
        """
        const normalizedUnit = core.normalizeCalculatorExpression("3 m + 40 cm");
        const normalizedArithmetic = core.normalizeCalculatorExpression("2 apples + 3");
        const length = core.evaluateCalculatorExpression("3 m + 40 cm");
        const subtraction = core.evaluateCalculatorExpression("1 km - 250 m");
        const scalarLeft = core.evaluateCalculatorExpression("2 * 3 m");
        const scalarRight = core.evaluateCalculatorExpression("3 m / 2");
        const time = core.evaluateCalculatorExpression("2 min + 30 s");
        const ratio = core.evaluateCalculatorExpression("120 s / 2 min");
        const repeatable = core.evaluateCalculatorExpression("3.4 m");
        const mismatch = core.evaluateCalculatorExpression("3 m + 2 s");
        const unsupported = core.evaluateCalculatorExpression("3 furlong + 2 m");
        const compound = core.evaluateCalculatorExpression("3 m * 2 s");
        const arithmetic = core.evaluateCalculatorExpression("2+3*4");
        const visibleLength = viewModel.buildCalculatorVisibleResultModel(length);
        const visibleMismatch = viewModel.buildCalculatorVisibleResultModel(mismatch);
        process.stdout.write(JSON.stringify({
          unitGrammar: core.unitGrammar,
          normalizedUnit,
          normalizedArithmetic,
          length,
          subtraction,
          scalarLeft,
          scalarRight,
          time,
          ratio,
          repeatable,
          mismatch,
          unsupported,
          compound,
          arithmetic,
          visibleLength,
          visibleMismatch
        }));
        """
    )

    assert result["unitGrammar"] == "calculator-unit-expression-v1"
    assert result["normalizedUnit"] == "3 m + 40 cm"
    assert result["normalizedArithmetic"] == "2  + 3"

    assert result["length"]["ok"] is True
    assert result["length"]["grammar"] == "calculator-unit-expression-v1"
    assert result["length"]["resultKind"] == "unit-quantity"
    assert result["length"]["dimension"] == "length"
    assert result["length"]["unit"] == "m"
    assert result["length"]["canonicalValue"] == 3.4
    assert result["length"]["displayValue"] == "3.4 m"
    assert result["length"]["statusText"] == "units normalized"

    assert result["subtraction"]["ok"] is True
    assert result["subtraction"]["displayValue"] == "0.75 km"
    assert result["subtraction"]["canonicalValue"] == 750

    assert result["scalarLeft"]["ok"] is True
    assert result["scalarLeft"]["displayValue"] == "6 m"
    assert result["scalarLeft"]["statusText"] == "unit scalar arithmetic complete"

    assert result["scalarRight"]["ok"] is True
    assert result["scalarRight"]["displayValue"] == "1.5 m"

    assert result["time"]["ok"] is True
    assert result["time"]["dimension"] == "time"
    assert result["time"]["unit"] == "min"
    assert result["time"]["displayValue"] == "2.5 min"
    assert result["time"]["canonicalValue"] == 150

    assert result["ratio"]["ok"] is True
    assert result["ratio"]["resultKind"] == "unit-scalar"
    assert result["ratio"]["displayValue"] == "1"
    assert result["ratio"]["statusText"] == "unit ratio complete"

    assert result["repeatable"]["ok"] is True
    assert result["repeatable"]["displayValue"] == "3.4 m"

    assert result["mismatch"]["ok"] is False
    assert result["mismatch"]["grammar"] == "calculator-unit-expression-v1"
    assert result["mismatch"]["parserCode"] == "unit-dimension-mismatch"
    assert result["mismatch"]["error"] == "cannot combine length and time units"

    assert result["unsupported"]["ok"] is False
    assert result["unsupported"]["parserCode"] == "unit-unsupported"

    assert result["compound"]["ok"] is False
    assert result["compound"]["parserCode"] == "compound-unit-unsupported"

    assert result["arithmetic"]["ok"] is True
    assert result["arithmetic"]["grammar"] == "calculator-arithmetic-expression-v1"
    assert result["arithmetic"]["value"] == 14

    assert result["visibleLength"]["displayExpression"] == "3.4 m"
    assert result["visibleLength"]["resultText"] == "3.4 m"
    assert result["visibleLength"]["statusText"] == "units normalized"
    assert result["visibleLength"]["runtimeResult"]["result"] == "3.4 m"
    assert result["visibleMismatch"]["displayExpression"] == "3 m + 2 s"
    assert result["visibleMismatch"]["resultText"] == "cannot combine length and time units"
    assert result["visibleMismatch"]["statusText"] == "error"



def test_arithmetic_parser_rejects_javascript_and_reports_bounded_failures() -> None:
    result = run_node_json(
        """
        const payloads = [
          "globalThis.process.exit()",
          "Math.max(1,2)",
          "constructor.constructor('return process')()",
          "1;2",
          "a=1",
          "import('fs')",
          "2**3",
          "1e3"
        ];
        const rejected = payloads.map((expression) => ({
          expression,
          result: core.evaluateCalculatorArithmeticExpression(expression)
        }));
        const nonFinite = core.evaluateCalculatorArithmeticExpression("1/0");
        const blank = core.evaluateCalculatorArithmeticExpression("");
        process.stdout.write(JSON.stringify({rejected, nonFinite, blank}));
        """
    )

    for entry in result["rejected"]:
        evaluation = entry["result"]
        assert evaluation["ok"] is False
        assert evaluation["parseStatus"] == "invalid"
        assert evaluation["parserCode"] in {
            "unsupported-token",
            "unexpected-token",
            "expected-token",
            "incomplete-expression",
        }
        assert isinstance(evaluation["errorPosition"], int)
        assert evaluation["error"]

    assert result["nonFinite"]["ok"] is False
    assert result["nonFinite"]["parseStatus"] == "valid"
    assert result["nonFinite"]["parserCode"] == "result-not-finite"
    assert result["nonFinite"]["error"] == "result is not finite"

    assert result["blank"]["ok"] is False
    assert result["blank"]["parseStatus"] == "invalid"
    assert result["blank"]["parserCode"] == "expression-required"



def test_model_expression_extraction_is_core_domain_logic() -> None:
    result = run_node_json(
        """
        const arithmetic = [
          core.extractCalculatorExpression("Use this: 2 + 3 * 4"),
          core.extractCalculatorExpression("```js\\n7 x 6\\n```"),
          core.extractCalculatorExpression("Please call Math.max(1, 2)")
        ];
        const graph = [
          core.extractCalculatorGraphExpression("f(x) = sin(x) + x^2"),
          core.extractCalculatorGraphExpression("y = sqrt(abs(x))"),
          core.extractCalculatorGraphExpression("window.alert(secret)")
        ];
        process.stdout.write(JSON.stringify({arithmetic, graph}));
        """
    )

    assert result["arithmetic"] == ["2 + 3 * 4", "7 * 6", ""]
    assert result["graph"] == ["sin(x)+x^2", "sqrt(abs(x))", ""]


def test_graph_parser_remains_deterministic_and_dom_independent() -> None:
    result = run_node_json(
        """
        const first = core.compileGraphExpression("sin(x) + x^2");
        const second = core.compileGraphExpression("sin(x) + x^2");
        const samples = [-2, -1, 0, 1, 2].map((x) => ({
          x,
          first: first(x),
          second: second(x)
        }));
        let unsupported;
        try {
          core.compileGraphExpression("window.alert(x)");
        } catch (error) {
          unsupported = {
            name: error.name,
            code: error.code,
            position: error.position,
            message: error.message
          };
        }
        process.stdout.write(JSON.stringify({
          expression: first.expression,
          grammar: first.grammar,
          parseStatus: first.parseStatus,
          tokenCount: first.tokenCount,
          samples,
          unsupported
        }));
        """
    )

    assert result["expression"] == "sin(x)+x^2"
    assert result["grammar"] == "calculator-graph-expression-v1"
    assert result["parseStatus"] == "valid"
    assert result["tokenCount"] > 0
    assert all(sample["first"] == sample["second"] for sample in result["samples"])
    assert result["unsupported"]["name"] == "CalculatorExpressionError"
    assert result["unsupported"]["code"] == "unsupported-name"
    assert result["unsupported"]["position"] == 0
