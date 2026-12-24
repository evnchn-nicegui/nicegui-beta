import { EditorView, keymap } from "@codemirror/view";
import { fromBase64, toBase64 } from "lib0/buffer";
import { yCollab, yUndoManagerKeymap } from "y-codemirror.next";
import { Awareness, removeAwarenessStates } from "y-protocols/awareness";
import * as Y from "yjs";

const SERVER = "server"; // origin of changes which must not be sent back
const CHUNK_SIZE = 500_000; // the server does not accept messages above 1 MB

// The browser's copy of a SharedText in Python. Being a Yjs document, it takes local edits right away
// and merges updates in any order and any number of times, so a sync repairs whatever got lost before.
export class SharedText {
  constructor(id, elementId, emit) {
    this.emit = emit;
    this.connected = false; // whether there has been a sync
    this.synced = false; // whether the server has got everything since the socket connected
    this.doc = new Y.Doc();
    this.text = this.doc.getText("text");
    this.awareness = new Awareness(this.doc);

    // NiceGUI reloads the page after a longer interruption; the document ID changes when the server has restarted.
    this.storageKey = `nicegui-shared-text-${id}-${elementId}`;
    const saved = sessionStorage.getItem(this.storageKey);
    if (saved) Y.applyUpdate(this.doc, fromBase64(saved), SERVER);
    sessionStorage.removeItem(this.storageKey);

    this.doc.on("update", (update, origin) => {
      if (origin !== SERVER) this.sendUpdate(update);
    });
    this.awareness.on("update", (_, origin) => {
      if (origin === "local") this.emit("shared-presence", this.awareness.getLocalState()?.cursor);
    });
    this.requestSync = this.requestSync.bind(this);
    this.save = this.save.bind(this);
    this.onDisconnect = () => (this.synced = false);
    window.socket.on("connect", this.requestSync);
    window.socket.on("disconnect", this.onDisconnect);
    window.addEventListener("pagehide", this.save);
    this.requestSync();
  }
  destroy() {
    this.save();
    window.socket.off("connect", this.requestSync);
    window.socket.off("disconnect", this.onDisconnect);
    window.removeEventListener("pagehide", this.save);
    this.doc.destroy(); // destroys the awareness as well, which removes the cursor in other editors
  }
  save() {
    if (!this.connected || this.synced) return;
    sessionStorage.setItem(this.storageKey, toBase64(Y.encodeStateAsUpdate(this.doc)));
  }
  extension() {
    return [
      yCollab(this.text, this.awareness),
      keymap.of(yUndoManagerKeymap),
      EditorView.theme({
        ".cm-content": { paddingTop: "1em" }, // space for the names above cursors in the first line
        ".cm-ySelectionInfo": { opacity: 1, fontFamily: "sans-serif", borderRadius: "3px" },
      }),
    ];
  }
  requestSync() {
    this.emit("shared-sync", { state: toBase64(Y.encodeStateVector(this.doc)) });
  }
  sync(update, state, presences) {
    this.applyUpdate(update);
    presences.forEach((presence) => this.applyPresence(presence));
    const missing = Y.encodeStateAsUpdate(this.doc, fromBase64(state));
    if (missing.length > 2) this.sendUpdate(missing); // an empty update has two bytes
    this.connected = true;
    this.synced = true;
  }
  sendUpdate(update) {
    const data = toBase64(update);
    for (let i = 0; i < data.length; i += CHUNK_SIZE) {
      this.emit("shared-update", { data: data.slice(i, i + CHUNK_SIZE), done: i + CHUNK_SIZE >= data.length });
    }
  }
  applyUpdate(update) {
    Y.applyUpdate(this.doc, fromBase64(update), SERVER);
  }
  applyPresence({ id, name, color, cursor }) {
    const colorLight = `color-mix(in srgb, ${color} 25%, transparent)`;
    this.awareness.states.set(id, { user: { name, color, colorLight }, cursor });
    this.awareness.meta.set(id, { clock: 0, lastUpdated: Date.now() }); // gets removed if there is no news for 30 seconds
    this.awareness.emit("change", [{ added: [], updated: [id], removed: [] }, SERVER]);
  }
  removePresence(id) {
    removeAwarenessStates(this.awareness, [id], SERVER);
  }
}
