// Renders the initial page content to HTML inside of V8 on the server, see ssr.py.
// Vue, Quasar, Tailwind and nicegui.js are the same files as in the browser, so the HTML matches what they build there.

// There is no DOM on the server. This stub accepts everything, unless specific properties are given.
function createStub(properties = {}) {
  return new Proxy(function () {}, {
    get: (_, key) => properties[key] ?? (key === Symbol.toPrimitive ? () => "" : stub),
    set: (_, key, value) => ((properties[key] = value), true),
    apply: () => stub,
    construct: () => stub,
  });
}
const stub = createStub();

let page; // what the current page needs in addition to its elements

var window = globalThis;
var navigator = { userAgent: "" };
var sessionStorage = {};
var screen = {};
var innerWidth = 1440;
var innerHeight = 0; // Quasar uses "100vh" until it knows the height
var matchMedia = () => createStub({ matches: false });
var console = stub;
var setTimeout = () => 0; // a page is rendered at once, so nothing should run later
var clearTimeout = () => {};
var document = createStub({
  body: createStub({
    style: createStub({ setProperty: (key, value) => page && (page.bodyStyle[key] = value) }),
  }),
  createElement: () => createStub(),
  getElementsByTagName: () => [{ appendChild: (style) => page.css.push(style.innerHTML) }],
  querySelectorAll: (selector) => {
    const query = { selector, classes: [], style: [], attributes: [] };
    page?.queries.push(query);
    return [
      {
        classList: { add: (...classes) => query.classes.push(...classes) },
        style: { setProperty: (...args) => query.style.push(args) },
        setAttribute: (...args) => query.attributes.push(args),
      },
    ];
  },
});
for (const name of `Blob CSS CSSImportRule CSSStyleRule Element Event File FileList HTMLElement IntersectionObserver
  MutationObserver Node ResizeObserver XMLHttpRequest addEventListener cancelAnimationFrame crypto getComputedStyle localStorage
  removeEventListener requestAnimationFrame visualViewport`.split(/\s+/)) {
  globalThis[name] ??= stub;
}

function loadVue(source) {
  const [, body, names] = source.match(/^([^]*)\bexport\s*\{([^{}]*)\};?\s*$/);
  window.Vue = new Function(`${body}; return { ${names.replace(/([\w$]+) as ([\w$]+)/g, "$2: $1")} };`)();
  // Quasar mounts apps for notifications and dialogs, which is not possible without a DOM.
  const { createApp } = Vue;
  Vue.createApp = (component) => Object.assign(createApp(component), { mount() {} });
  // Quasar's components clean up when being unmounted, which happens right after rendering the page.
  Vue.onBeforeUnmount = Vue.onUnmounted = (hook) => page.cleanup.push(hook);
}

var DOMPurify = { sanitize: (html) => html }; // all HTML is sanitized in Python

const components = {
  // These components set their content after mounting, which does not happen on the server.
  "nicegui-html": { props: ["innerHTML", "sanitize", "tag"], render: renderInnerHtml },
  "nicegui-markdown": {
    props: ["innerHTML", "sanitize", "resourceName", "dynamicResourcePath", "useMermaid"],
    render: renderInnerHtml,
  },
};

function renderInnerHtml() {
  return Vue.h(this.tag || "div", { innerHTML: this.innerHTML });
}

function registerComponent(tag, source) {
  source = source.replace(/^import\s[^;]*?from\s+"[^"]+";$/gm, "").replace(/^export default /m, "return ");
  try {
    components[tag] ??= new Function(source)();
  } catch (e) {
    components[tag] = { render: () => Vue.h("div") }; // needs its library right away, so there is only an empty box
  }
}

const VOID_TAG = /^(area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr)$/;
const CONTROL_TAG = /^(button|input|select|textarea)$/;
const IGNORED_ATTRIBUTE = /^(key|ref|ref_for|ref_key|innerHTML|textContent)$|^on[^a-z]|^\.|[\s"'<>/=]/;
const MEDIA_TAG = /^(audio|embed|iframe|object|source|video)$/;
const BOOLEAN_ATTRIBUTE =
  /^(allowfullscreen|async|autofocus|autoplay|checked|controls|default|disabled|hidden|inert|loop|multiple|muted|novalidate|open|playsinline|readonly|required|reversed|selected)$/i;

const HTML_ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => HTML_ENTITIES[char]);

function renderStyle(style) {
  if (typeof style === "string") return style;
  return Object.entries(style)
    .filter(([_, value]) => typeof value === "string" || typeof value === "number")
    .map(([key, value]) => `${key.startsWith("--") ? key : key.replace(/[A-Z]/g, "-$&").toLowerCase()}:${value};`)
    .join("");
}

function renderAttributes(tag, props) {
  let result = "";
  for (let [key, value] of Object.entries(props ?? {})) {
    if (IGNORED_ATTRIBUTE.test(key) || (tag === "textarea" && key === "value")) continue;
    if (MEDIA_TAG.test(tag) && /^(data|src)$/.test(key)) continue; // would be requested and played twice
    if (key === "style") value = renderStyle(value ?? {}) || undefined;
    if (!["string", "number", "boolean"].includes(typeof value)) continue;
    if (!BOOLEAN_ATTRIBUTE.test(key)) result += ` ${key}="${escapeHtml(value)}"`;
    else if (value || value === "") result += ` ${key}`;
  }
  // Vue will replace the form controls, so the user should not type into them before.
  return CONTROL_TAG.test(tag) ? result + " inert" : result;
}

// Vue's server renderer is not part of its browser build, but the utilities behind it are.
function renderVNode(vnode, parent, output) {
  const { type, children, shapeFlag } = vnode;
  if (type === Vue.Text) output.push(escapeHtml(children));
  else if (type === Vue.Fragment) renderChildren(children, parent, output);
  else if (shapeFlag & 1) renderElement(vnode, parent, output);
  else if (shapeFlag & 6) renderComponent(vnode, parent, output);
  // comments and teleports (e.g. dialogs, menus, tooltips) are not needed
}

function renderChildren(children, parent, output) {
  children.forEach((child) => renderVNode(Vue.ssrUtils.normalizeVNode(child), parent, output));
}

function renderElement(vnode, parent, output) {
  const { type: tag, children, shapeFlag, dirs } = vnode;
  if (tag === "script" || !/^[a-z][\w.:-]*$/i.test(tag)) return;
  const directiveProps = (dirs ?? []).map((binding) => binding.dir.getSSRProps?.(binding, vnode) ?? {});
  const props = Vue.mergeProps(vnode.props ?? {}, ...directiveProps);
  output.push(`<${tag}${renderAttributes(tag, props)}>`);
  if (VOID_TAG.test(tag)) return;
  const text = props.textContent ?? (tag === "textarea" ? props.value : undefined);
  if (props.innerHTML !== undefined) output.push({ unsafeHtml: String(props.innerHTML ?? "") });
  else if (text !== undefined) output.push(escapeHtml(text));
  else if (shapeFlag & 8) output.push(escapeHtml(children));
  else if (shapeFlag & 16) renderChildren(children, parent, output);
  output.push(`</${tag}>`);
}

function renderComponent(vnode, parent, output) {
  const { type } = vnode;
  const content = [];
  output.push(content);
  const render = () => {
    try {
      if (type.template && !type.render) type.render = Vue.compile(type.template);
      const instance = Vue.ssrUtils.createComponentInstance(vnode, parent, null);
      Vue.ssrUtils.setupComponent(instance, true);
      // These components determine their URL after mounting.
      type.methods?.compute_href?.call(instance.proxy);
      type.methods?.compute_src?.call(instance.proxy);
      // These components have no content, but affect the page after mounting.
      if (["nicegui-colors", "nicegui-dark_mode", "nicegui-query"].some((tag) => type === components[tag])) {
        type.mounted.call(instance.proxy);
      }
      renderVNode(Vue.ssrUtils.renderComponentRoot(instance), instance, content);
      instance.scope.stop();
    } catch (error) {
      page.errors.push(String(error.stack));
    }
  };
  // The padding of the page container depends on the drawers and the footer, which come later.
  if (type.name === "QPageContainer") page.deferred.push(render);
  else render();
}

function renderPage(elements, options) {
  elements = JSON.parse(elements);
  Object.values(elements).forEach(replaceUndefinedAttributes);
  page = { bodyStyle: {}, cleanup: [], css: [], dark: options.dark, deferred: [], errors: [], queries: [] };
  window.path_prefix = options.prefix;
  darkSetter = (dark) => (page.dark = dark ?? null);
  app = Vue.createApp({ render: () => renderRecursively(elements, 0) });
  app.config.errorHandler = (error) => page.errors.push(String(error.stack));
  const context = {};
  app.provide(Vue.ssrContextKey, context);
  app.use(Quasar, { config: options.config });
  Quasar.lang.set(Quasar.lang[options.language.replace("-", "")]);
  Quasar.Dark.set(options.dark === true);
  Object.entries(options.config.brand).forEach(([name, color]) => (page.bodyStyle[`--q-${name}`] = color));
  applyColors(options.config.brand);
  for (const tag in components) app.component(tag, components[tag]);

  const vnode = Vue.createVNode(app._component);
  vnode.appContext = app._context;
  const output = [];
  renderVNode(vnode, null, output);
  page.deferred.forEach((render) => render());
  for (const hook of [...(context.__watcherHandles ?? []), ...page.cleanup]) {
    try {
      hook();
    } catch {} // some components can only clean up what they have mounted
  }

  const chunks = [""]; // alternating between HTML and unsafe HTML, which is sanitized in Python
  for (const chunk of output.flat(Infinity)) {
    if (typeof chunk === "string") chunks[chunks.length - 1] += chunk;
    else chunks.push(chunk.unsafeHtml, "");
  }
  const { bodyStyle, css, dark, errors, queries } = page;
  page = undefined;
  return { chunks, bodyStyle: renderStyle(bodyStyle), css: css.join("\n"), dark, errors, queries };
}

let tailwindSheet;

function buildTailwind(source, classes, styles) {
  tailwindSheet = {};
  const document = createStub({
    createElement: () => tailwindSheet,
    querySelectorAll: (selector) =>
      selector === "[class]" ? [{ classList: classes }] : styles.map((textContent) => ({ textContent })),
  });
  new Function("document", "performance", source)(document, stub);
}

function getTailwindCss() {
  return tailwindSheet.textContent;
}
