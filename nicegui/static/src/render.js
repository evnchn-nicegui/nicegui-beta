import { app } from "./app.js";
import { False } from "./constants.js";
import { HTML_ID_PREFIX } from "./elements.js";
import { stringifyEventArgs, throttle } from "./events.js";

// One component per slot template, so Vue sees the same component type on every render
// and patches the slot in place instead of unmounting and remounting it (#6284).
const slotComponents = new Map();

export function renderRecursively(elements, id, propsContext) {
  const element = elements[id];
  if (element === undefined) {
    return;
  }

  // a string for plain HTML elements, also in Vue's production build, where isNativeTag is always false
  const component = app.config.isNativeTag(element.tag) ? element.tag : Vue.resolveComponent(element.tag);
  // Plain HTML elements get a string, so Vue only writes it when it changes and client-side changes survive (#6657).
  // Components keep the object, because Vue would split a string at semicolons inside quotes or parentheses (#6584).
  let style = Object.keys(element.style).length ? element.style : undefined;
  if (typeof component === "string" && style) {
    style = Object.entries(element.style).reduce((str, [p, val]) => `${str}${p}:${val};`, "");
  }
  const props = {
    id: HTML_ID_PREFIX + id,
    ref: "r" + id,
    key: id, // HACK: workaround for #600 and #898
    class: element.class.join(" ") || undefined,
    style: style,
    ...element.props,
  };
  Object.entries(props).forEach(([key, value]) => {
    if (key.startsWith(":")) {
      if (typeof value !== "string") {
        // parsed lists and dicts are values, not JS expressions (#6493)
        props[key.substring(1)] = value;
        delete props[key];
        return;
      }
      try {
        try {
          props[key.substring(1)] = new Function("props", `return (${value})`)(propsContext);
        } catch (e) {
          props[key.substring(1)] = eval(value);
        }
        delete props[key];
      } catch (e) {
        console.error(`Error while converting ${key} attribute to function:`, e);
      }
    }
  });
  element.events.forEach((event) => {
    let event_name = "on" + event.type[0].toLocaleUpperCase() + event.type.substring(1);
    event.specials.forEach((s) => (event_name += s[0].toLocaleUpperCase() + s.substring(1)));

    const emit = (...args) => {
      const emitter = () =>
        window.socket.emit("event", {
          id: id,
          client_id: window.clientId,
          listener_id: event.listener_id,
          args: stringifyEventArgs(args, event.args),
        });
      const delayed_emitter = () => {
        if (window.did_handshake) emitter();
        else setTimeout(delayed_emitter, 10);
      };
      throttle(delayed_emitter, event.throttle, event.leading_events, event.trailing_events, event.listener_id);
      if (element.props["loopback"] === False && event.type == "update:modelValue") {
        element.props["model-value"] = args[0];
      }
    };

    let handler;
    if (event.js_handler) {
      const props = propsContext; // make `props` accessible from inside the event handler
      handler = eval(event.js_handler);
    } else {
      handler = emit;
    }

    handler = Vue.withModifiers(handler, event.modifiers);
    handler = event.keys.length ? Vue.withKeys(handler, event.keys) : handler;
    if (props[event_name]) {
      props[event_name].push(handler);
    } else {
      props[event_name] = [handler];
    }
  });
  const slots = {};
  Object.entries(element.slots).forEach(([name, data]) => {
    slots[name] = (props) => {
      const rendered = [];
      if (data.template) {
        if (!slotComponents.has(data.template)) {
          slotComponents.set(data.template, {
            props: { props: { type: Object, default: () => ({}) } },
            template: data.template,
          });
        }
        rendered.push(Vue.h(slotComponents.get(data.template), { props: props }));
      }
      if (name === "default" && element.text !== null) {
        rendered.push(element.text);
      }
      for (const id of data.ids) {
        rendered.push(renderRecursively(elements, id, props || propsContext));
      }
      return rendered;
    };
  });
  return Vue.h(component, props, slots);
}
