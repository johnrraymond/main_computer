// Spreadsheet BASIC code-cell worker. User code runs in this worker through wwwBASIC.
function spreadsheetBasicDuration(startedAt) {
  return Math.max(0, Date.now() - startedAt);
}
function spreadsheetBasicErrorMessage(error) {
  return error && error.message ? error.message : String(error || "BASIC worker failed.");
}
function spreadsheetLoadWwwBasic(request) {
  if (!request.basic_runtime_b64) throw new Error("BASIC_RUNTIME_NOT_INSTALLED");
  try {
    const source = new TextDecoder().decode(Uint8Array.from(atob(request.basic_runtime_b64), ch => ch.charCodeAt(0)));
    const exports = {}, module = {exports};
    // wwwBASIC's non-window entry uses the CommonJS exports object.
    const runtime = new Function("exports", "module", source + "\n;return module.exports;")(exports, module);
    if (typeof runtime.Basic !== "function") throw new Error("Basic export missing");
    return runtime;
  } catch (error) {
    throw new Error("Could not initialize wwwBASIC: " + spreadsheetBasicErrorMessage(error));
  }
}

function spreadsheetBasicAppendOutput(stdout, value) {
  if (value === undefined) return stdout + "\n";
  if (value === null) return stdout;
  if (typeof value === "number") return stdout + String.fromCharCode(value);
  return stdout + String(value);
}

function spreadsheetBasicLastValue(stdout) {
  const lines = String(stdout || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (!lines.length) return null;
  const last = lines[lines.length - 1];
  const numeric = Number(last);
  return Number.isFinite(numeric) ? numeric : last;
}

function spreadsheetBasicNormalizeRef(ref) {
  return String(ref || "").trim().toUpperCase();
}

function spreadsheetBasicActiveCells(request) {
  const workbook = request.workbook_snapshot || {};
  const activeSheet = request.active_sheet || workbook.active_sheet || "Sheet1";
  return workbook.sheets?.[activeSheet]?.cells || {};
}

function spreadsheetBasicCellValue(cells, ref) {
  const cell = cells[spreadsheetBasicNormalizeRef(ref)];
  if (!cell) return "";
  if (cell && typeof cell === "object") return cell.value ?? "";
  return cell ?? "";
}

function spreadsheetBasicScalar(value) {
  if (value == null) return "";
  if (typeof value === "number" || typeof value === "boolean" || typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function spreadsheetBasicResponse(request, startedAt, overrides) {
  self.postMessage({
    id: request.id,
    ok: false,
    value: null,
    writes: [],
    output_parts: [],
    dependencies: [],
    error: null,
    duration_ms: spreadsheetBasicDuration(startedAt),
    ...(overrides || {}),
  });
}

async function spreadsheetRunBasic(runtime, source, stdoutState, request, dependencies, writes, resultState) {
  const cells = spreadsheetBasicActiveCells(request);
  const addDependency = (ref) => {
    const normalized = spreadsheetBasicNormalizeRef(ref);
    if (normalized && !dependencies.includes(normalized)) dependencies.push(normalized);
    return normalized;
  };
  const readCell = (ref) => spreadsheetBasicScalar(spreadsheetBasicCellValue(cells, addDependency(ref)));
  const writeCell = (ref, value) => {
    const target = spreadsheetBasicNormalizeRef(ref);
    writes.push({kind: "write", target, value: spreadsheetBasicScalar(value)});
    return value;
  };
  const attachCell = (ref, sourceText) => {
    const target = spreadsheetBasicNormalizeRef(ref);
    const sourceValue = String(sourceText || "");
    writes.push({kind: "attachCode", target, language: "basic", source: sourceValue, value: sourceValue});
    return sourceValue;
  };
  const numeric = (ref) => {
    const value = Number(readCell(ref));
    return Number.isFinite(value) ? value : 0;
  };
  // Upstream exposes external statements/calls with typed input/output
  // arguments, not arbitrary expression functions. BASIC wrappers provide
  // the documented workbook expressions without substituting cell data into code.
  const prelude = `FUNCTION GETNUMBER(ref$)
MCGETNUMBER ref$, GETNUMBER
END FUNCTION
FUNCTION GETCELL(ref$)
MCGETNUMBER ref$, GETCELL
END FUNCTION
FUNCTION GETCELL$(ref$)
MCGETTEXT ref$, GETCELL$
END FUNCTION
SUB SPREADSHEET_ATTACH(ref$, code$)
MCATTACH ref$, code$
END SUB
SUB CELL_EVAL(code$)
MCEVAL code$
END SUB
`;
  return await new Promise((resolve, reject) => {
    const bindings = {
      PutCh(value) {
        stdoutState.text = spreadsheetBasicAppendOutput(stdoutState.text, value);
        if (stdoutState.text.length > 100000) throw new Error("BASIC_OUTPUT_LIMIT");
      },
      Halt() { resolve(null); },
      statement_mcgetnumber_io(ref) { return [numeric(ref)]; },
      statement_mcgettext_io(ref) { return [String(readCell(ref))]; },
      statement_setcell_ii: writeCell,
      call_setcell_ii: writeCell,
      statement_write_ii: writeCell,
      call_write_ii: writeCell,
      statement_writerange_ii(ref, value) {
        const array = typeof value === "string" ? JSON.parse(value) : value;
        if (!Array.isArray(array)) throw new Error("BASIC_RANGE_REQUIRES_JSON_ARRAY");
        writes.push({kind: "writeRange", target: spreadsheetBasicNormalizeRef(ref), value: array});
      },
      call_writerange_ii(ref, value) { bindings.statement_writerange_ii(ref, value); },
      statement_setresult_i(value) { resultState.value = spreadsheetBasicScalar(value); },
      call_setresult_i(value) { resultState.value = spreadsheetBasicScalar(value); },
      statement_mcattach_ii: attachCell,
      statement_mceval_i(value) { resultState.eval_source = String(value); },
    };
    // wwwBASIC reports compiler errors to console.error and may return void.
    // Its Halt binding, not the initial call's return, signals completion.
    const originalError = console.error;
    console.error = (...args) => { reject(new Error("BASIC_COMPILER_ERROR: " + args.map(String).join(" "))); };
    try {
      runtime.Basic(prelude + String(source || "") + "\n", {bindings});
    } catch (error) { reject(error); }
    finally { console.error = originalError; }
  });
}

self.onmessage = async (event) => {
  const request = event.data || {};
  const startedAt = Date.now();
  const outputParts = [];
  const stdoutState = {text: ""};
  const dependencies = [];
  const writes = [];
  const resultState = {value: null, eval_source: ""};

  try {
    const runtime = spreadsheetLoadWwwBasic(request);
    const program = await spreadsheetRunBasic(runtime, request.source, stdoutState, request, dependencies, writes, resultState);
    const value = resultState.value !== null && resultState.value !== undefined
      ? resultState.value
      : program && Object.prototype.hasOwnProperty.call(program, "RESULT")
        ? program.RESULT
        : spreadsheetBasicLastValue(stdoutState.text);

    if (stdoutState.text.trim()) outputParts.push({kind: "stdout", title: "stdout", content: stdoutState.text.trimEnd(), metadata: {}});
    if (resultState.eval_source) outputParts.push({kind: "text", title: "CELL_EVAL source", content: resultState.eval_source, metadata: {language: "basic"}});
    if (value !== null && value !== undefined) outputParts.push({kind: "text", title: "Result", content: value, metadata: {}});
    writes.forEach((write) => outputParts.push({kind: "write_preview", title: write.kind === "attachCode" ? "Attach preview" : "Write preview", content: write, metadata: write}));
    if (!outputParts.length) outputParts.push({kind: "text", title: "BASIC", content: "BASIC cell completed.", metadata: {}});

    spreadsheetBasicResponse(request, startedAt, {
      ok: true,
      value,
      writes,
      dependencies,
      output_parts: outputParts,
      error: null,
    });
  } catch (error) {
    if (stdoutState.text.trim()) outputParts.push({kind: "stdout", title: "stdout", content: stdoutState.text.trimEnd(), metadata: {}});
    const message = spreadsheetBasicErrorMessage(error);
    const title = message.includes("wwwBASIC") || message.includes("basic.Basic") ? "BASIC runtime load failed" : "BASIC error";
    outputParts.push({kind: "error", title, content: message, metadata: {}});
    spreadsheetBasicResponse(request, startedAt, {
      ok: false,
      value: null,
      writes: [],
      dependencies,
      output_parts: outputParts,
      error: message,
    });
  }
};
