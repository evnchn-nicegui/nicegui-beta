// Loaded first on every page when `app.config.strict_csp` is set, and never otherwise.
// The browser then refuses `eval` and `new Function`, so this file replaces both with inline scripts that carry the page's nonce.
{
  const nonce = document.currentScript.nonce;
  let failure; // the error thrown by the script which is currently running

  window.addEventListener(
    "error",
    (event) => {
      if (!failure) return;
      failure.error = event.error;
      event.preventDefault();
      event.stopImmediatePropagation();
    },
    true,
  );

  function evaluate(expression) {
    const outerFailure = failure;
    failure = {};
    const script = document.createElement("script");
    script.nonce = nonce;
    script.textContent = `window.__nicegui_csp_result = (${expression}\n)`;
    document.head.append(script); // runs synchronously
    script.remove();
    const result = window.__nicegui_csp_result;
    delete window.__nicegui_csp_result;
    const innerFailure = failure;
    failure = outerFailure;
    if ("error" in innerFailure) throw innerFailure.error;
    return result;
  }

  // NOTE: only expressions yield a value, statements raise a SyntaxError like `return` does (see `runJavascript`)
  window.eval = (code) => (typeof code === "string" ? evaluate(code.replace(/;\s*$/, "")) : code);

  const NativeFunction = window.Function;
  window.Function = function (...args) {
    const body = args.pop() ?? "";
    return evaluate(`function anonymous(${args.join(",")}\n) {\n${body}\n}`);
  };
  window.Function.prototype = NativeFunction.prototype;
  NativeFunction.prototype.constructor = window.Function;

  // the replaced `eval` can't see local variables, so nicegui.js passes them explicitly
  window.evaluateEventHandler = (code, emit, props) => new Function("emit", "props", `return (${code}\n)`)(emit, props);
}
