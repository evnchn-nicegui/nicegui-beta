import { mounted_app } from "./app.js";
import { logAndEmit } from "./messages.js";

export function replaceUndefinedAttributes(element) {
  element.class ??= [];
  element.style ??= {};
  element.props ??= {};
  element.text ??= null;
  element.events ??= [];
  // NOTE: these are the defaults omitted by `EventListener.to_dict` in event_listener.py
  element.events.forEach((event) => {
    event.specials ??= [];
    event.modifiers ??= [];
    event.keys ??= [];
    event.args ??= null;
    event.throttle ??= 0;
    event.leading_events ??= true;
    event.trailing_events ??= true;
    event.js_handler ??= null;
  });
  element.update_method ??= null;
  element.slots = {
    default: { ids: element.children || [] },
    ...element.slots,
  };
}

export const HTML_ID_PREFIX = "ng-";

function parseHtmlId(htmlId) {
  return htmlId.startsWith(HTML_ID_PREFIX) ? Number(htmlId.slice(HTML_ID_PREFIX.length)) : NaN;
}

export function getElement(id) {
  const _id = id instanceof Element ? parseHtmlId(id.id) : id;
  return mounted_app.$refs["r" + _id];
}

function getHtmlElement(id) {
  let id_as_a_string = id.toString();
  if (!id_as_a_string.startsWith(HTML_ID_PREFIX)) {
    id_as_a_string = HTML_ID_PREFIX + id_as_a_string;
  }
  return document.getElementById(id_as_a_string);
}

function runMethod(target, method_name, args) {
  if (typeof target === "object") {
    if (method_name in target) {
      return target[method_name](...args);
    }
  } else {
    const element = getElement(target);
    if (element === null || element === undefined) return;
    if (method_name in element) {
      return element[method_name](...args);
    } else if (method_name in (element.$refs.qRef || [])) {
      return element.$refs.qRef[method_name](...args);
    }
  }
  let msg = `Method "${method_name}" not found.`;
  if (method_name.includes("=>") || method_name.startsWith("(")) {
    msg += " To run arbitrary JavaScript, use ui.run_javascript() instead.";
  }
  logAndEmit("error", msg);
}

function getComputedProp(target, prop_name) {
  if (typeof target === "object" && prop_name in target) {
    return target[prop_name];
  }
  const element = getElement(target);
  if (element === null || element === undefined) return;
  if (prop_name in element) {
    return element[prop_name];
  } else if (prop_name in (element.$refs.qRef || [])) {
    return element.$refs.qRef[prop_name];
  }
}
