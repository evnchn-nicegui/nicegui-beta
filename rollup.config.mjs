export default {
  input: "nicegui/static/src/index.js",
  output: {
    file: "nicegui/static/nicegui.js",
    format: "es", // plain top-level code without a wrapper, so that functions and variables stay global
    banner: "// Generated from nicegui/static/src by `npm run build:nicegui-js`, do not edit.",
  },
  treeshake: false,
  onLog(level, log, handler) {
    if (["EVAL", "CIRCULAR_DEPENDENCY"].includes(log.code)) return; // both are intended
    handler(level, log);
  },
};
