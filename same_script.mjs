#!/usr/bin/env node
// Check that two classic browser scripts are the same program: node same_script.mjs old.js new.js
//
// Allowed differences are formatting, comments, and the order of
// - top-level functions, because the browser hoists them before it runs anything
// - top-level declarations of plain values, as long as all of them come before the first statement which runs other code
// Everything else has to be the same syntax tree in the same order. There is no scoring and no "probably the same".
//
// Not covered: code which looks at its own source (`toString`), its line numbers, or the order of the keys of `window`.
import { readFileSync } from "node:fs";
import { parseAst } from "rollup/parseAst";

function serialize(node) {
  return JSON.stringify(node, (key, value) => {
    if (key === "start" || key === "end") return undefined;
    return typeof value === "bigint" ? `${value}n` : value;
  });
}

function isPlainValue(node) {
  if (!node || node.type === "Literal") return true;
  if (node.type === "Identifier") return node.name === "undefined";
  return node.type === "NewExpression" && node.callee.name === "Map" && node.arguments.length === 0;
}

function read(path) {
  const source = readFileSync(path, "utf8");
  const movable = new Map(); // name -> syntax tree
  const ordered = [];
  for (const node of parseAst(source).body) {
    const isFunction = node.type === "FunctionDeclaration";
    const isValue =
      node.type === "VariableDeclaration" &&
      node.kind !== "var" &&
      node.declarations.every((d) => d.id.type === "Identifier" && isPlainValue(d.init)) &&
      ordered.length === 0;
    if (isFunction || isValue) {
      const name = isFunction ? node.id.name : node.declarations.map((d) => d.id.name).join();
      if (movable.has(name)) throw new Error(`${path} declares ${name} twice`);
      if (["Map", "undefined"].includes(name)) throw new Error(`${path} redefines ${name}`); // see isPlainValue
      movable.set(name, serialize(node));
    } else {
      ordered.push({ text: serialize(node), label: source.slice(node.start, node.end).split("\n")[0].slice(0, 80) });
    }
  }
  return { movable, ordered };
}

const [before, after] = process.argv.slice(2, 4).map(read);
const problems = [];
for (const [name, text] of before.movable) {
  if (!after.movable.has(name)) problems.push(`${name} is gone or has moved behind running code`);
  else if (after.movable.get(name) !== text) problems.push(`${name} has changed`);
}
for (const name of after.movable.keys()) if (!before.movable.has(name)) problems.push(`${name} is new`);
for (let i = 0; i < Math.max(before.ordered.length, after.ordered.length); i++) {
  const [a, b] = [before.ordered[i], after.ordered[i]];
  if (a?.text !== b?.text) problems.push(`statement "${a?.label ?? "(none)"}" became "${b?.label ?? "(none)"}"`);
}
problems.forEach((problem) => console.error(problem));
if (problems.length) process.exit(1);
console.log(`Same program: ${before.movable.size} functions and values, ${before.ordered.length} statements in order.`);
