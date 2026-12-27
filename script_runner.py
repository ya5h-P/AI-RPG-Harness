from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

try:
    import resource as _resource
except ImportError:
    _resource = None  # type: ignore[assignment]

_SANDBOX_RLIMIT_CPU_SECONDS = 10
_SANDBOX_RLIMIT_AS_BYTES = 1536 * 1024 * 1024


def _apply_sandbox_rlimits() -> None:
    if _resource is None:
        return
    for limit_name, cap in (
        ("RLIMIT_CPU", _SANDBOX_RLIMIT_CPU_SECONDS),
        ("RLIMIT_CORE", 0),
        ("RLIMIT_AS", _SANDBOX_RLIMIT_AS_BYTES),
    ):
        res_id = getattr(_resource, limit_name, None)
        if res_id is None:
            continue
        try:
            soft, hard = _resource.getrlimit(res_id)
            if hard != _resource.RLIM_INFINITY and cap > hard:
                cap = hard
            new_soft = cap if (soft == _resource.RLIM_INFINITY or soft > cap) else soft
            new_hard = cap if (hard == _resource.RLIM_INFINITY or hard > cap) else hard
            _resource.setrlimit(res_id, (new_soft, new_hard))
        except (ValueError, OSError):
            pass

NODE_SANDBOX_SCRIPT = r"""
"use strict";
const vm = require("vm");
const util = require("util");

const MAX_STDIN_BYTES = 8 * 1024 * 1024;
const MAX_STDOUT_BYTES = 8 * 1024 * 1024;
const stdinChunks = [];
let stdinBytes = 0;
let stdinExceeded = false;

process.stdin.on("data", (chunk) => {
  if (stdinExceeded) return;
  const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk), "utf8");
  if (stdinBytes + buf.length > MAX_STDIN_BYTES) {
    stdinExceeded = true;
    process.stderr.write("Script input exceeded size limit\n");
    process.exit(1);
  }
  stdinBytes += buf.length;
  stdinChunks.push(buf);
});

const GUEST_BOOTSTRAP_JS = `
"use strict";
(() => {
  const _JSON_parse = JSON.parse;
  const _JSON_stringify = JSON.stringify;
  const _Array_isArray = Array.isArray;
  const _Object_keys = Object.keys;
  const _Object_defineProperty = Object.defineProperty;
  const _Math_random = Math.random;
  const _Number = Number;
  const _Number_isInteger = Number.isInteger;
  const _String = String;
  const _Boolean = Boolean;
  const _WeakSet = WeakSet;

  const safeJsonStringify = (val) => {
    const seen = new _WeakSet();
    return _JSON_stringify(val, (_k, v) => {
      if (v && typeof v === "object") {
        if (seen.has(v)) return "[Circular]";
        seen.add(v);
      }
      return v;
    });
  };

  const MAX_LOGS = 200;
  const MAX_LOG_LEN = 2000;
  let logs = [];
  let hadInitialMemory = false;
  let origInputText = "";

  const formatArg = (a) => {
    let s;
    if (typeof a === "string") {
      s = a;
    } else {
      try {
        s = _JSON_stringify(a);
        if (s === undefined) s = _String(a);
      } catch {
        try { s = _String(a); } catch { s = "[unprintable]"; }
      }
    }
    return s.length > MAX_LOG_LEN ? s.slice(0, MAX_LOG_LEN) + "..." : s;
  };

  const pushLog = (prefix, args) => {
    if (logs.length >= MAX_LOGS) return;
    const parts = [];
    for (let i = 0; i < args.length; i++) {
      parts.push(formatArg(args[i]));
    }
    const line = prefix + parts.join(" ");
    logs.push(line.length > MAX_LOG_LEN + 16 ? line.slice(0, MAX_LOG_LEN + 16) + "..." : line);
  };

  const sandboxConsole = {
    log: (...args) => pushLog("[log] ", args),
    info: (...args) => pushLog("[info] ", args),
    warn: (...args) => pushLog("[warn] ", args),
    error: (...args) => pushLog("[error] ", args),
  };

  const makeCompatCard = (raw) => {
    const src = raw && typeof raw === "object" ? raw : {};
    let entryVal = _String(src.entry ?? src.value ?? "");
    let typeVal = _String(src.type ?? src.card_type ?? "Custom");
    let isPinnedVal = _Boolean(src.is_pinned ?? src.isPinned ?? false);
    let useForCharVal = _Boolean(src.use_for_character_creation ?? src.useForCharacterCreation ?? false);
    const card = {
      id: _String(src.id || _Math_random().toString(16).slice(2, 12)),
      title: _String(src.title ?? src.keys ?? "Card"),
      keys: _String(src.keys ?? ""),
      description: _String(src.description ?? ""),
      _origEntry: entryVal,
    };
    _Object_defineProperty(card, "entry", {
      enumerable: true,
      configurable: true,
      get: () => entryVal,
      set: (v) => { entryVal = _String(v ?? ""); },
    });
    _Object_defineProperty(card, "value", {
      enumerable: true,
      configurable: true,
      get: () => entryVal,
      set: (v) => { entryVal = _String(v ?? ""); },
    });
    _Object_defineProperty(card, "type", {
      enumerable: true,
      configurable: true,
      get: () => typeVal,
      set: (v) => { typeVal = _String(v ?? "Custom"); },
    });
    _Object_defineProperty(card, "card_type", {
      enumerable: true,
      configurable: true,
      get: () => typeVal,
      set: (v) => { typeVal = _String(v ?? "Custom"); },
    });
    _Object_defineProperty(card, "is_pinned", {
      enumerable: true,
      configurable: true,
      get: () => isPinnedVal,
      set: (v) => { isPinnedVal = _Boolean(v); },
    });
    _Object_defineProperty(card, "isPinned", {
      enumerable: true,
      configurable: true,
      get: () => isPinnedVal,
      set: (v) => { isPinnedVal = _Boolean(v); },
    });
    _Object_defineProperty(card, "use_for_character_creation", {
      enumerable: true,
      configurable: true,
      get: () => useForCharVal,
      set: (v) => { useForCharVal = _Boolean(v); },
    });
    _Object_defineProperty(card, "useForCharacterCreation", {
      enumerable: true,
      configurable: true,
      get: () => useForCharVal,
      set: (v) => { useForCharVal = _Boolean(v); },
    });
    return card;
  };

  const serializeCompatCard = (raw) => {
    const src = raw && typeof raw === "object" ? raw : {};
    const orig = typeof src._origEntry === "string" ? src._origEntry : null;
    let entryVal = src.entry;
    if (orig !== null && src.value !== undefined && _String(src.value) !== orig && _String(src.entry ?? "") === orig) {
      entryVal = _String(src.value);
    } else if (entryVal === undefined) {
      entryVal = src.value;
    }
    const typeVal = src.type ?? src.card_type ?? "Custom";
    return {
      id: _String(src.id || _Math_random().toString(16).slice(2, 12)),
      title: _String(src.title ?? src.keys ?? "Card"),
      type: _String(typeVal),
      card_type: _String(typeVal),
      keys: _String(src.keys ?? ""),
      entry: _String(entryVal ?? ""),
      value: _String(entryVal ?? ""),
      description: _String(src.description ?? ""),
      is_pinned: _Boolean(src.is_pinned ?? src.isPinned ?? false),
      use_for_character_creation: _Boolean(src.use_for_character_creation ?? src.useForCharacterCreation ?? false),
    };
  };

  const init = (payloadJson) => {
    const input = _JSON_parse(payloadJson);
    origInputText = input.text;
    const initState = input.state && typeof input.state === "object" ? input.state : {};
    hadInitialMemory = _Boolean(initState.memory && typeof initState.memory === "object");
    if (!hadInitialMemory) {
      initState.memory = {};
    }

    const storyCards = _Array_isArray(input.storyCards)
      ? input.storyCards.map(makeCompatCard)
      : [];

    const addStoryCard = (keys, entry, type = "Custom", title = "", description = "", options = null) => {
      let opts = options && typeof options === "object" ? options : null;
      let kVal = keys;
      let eVal = entry;
      let tVal = type;
      let tiVal = title;
      let dVal = description;
      if (kVal && typeof kVal === "object" && !_Array_isArray(kVal)) {
        opts = kVal;
        kVal = opts.keys ?? "";
        eVal = opts.entry ?? opts.value ?? "";
        tVal = opts.type ?? opts.card_type ?? "Custom";
        tiVal = opts.title ?? "";
        dVal = opts.description ?? "";
      } else if (tVal && typeof tVal === "object") {
        opts = tVal;
        tVal = opts.type ?? "Custom";
      } else if (tiVal && typeof tiVal === "object") {
        opts = tiVal;
        tiVal = opts.title ?? "";
      } else if (dVal && typeof dVal === "object") {
        opts = dVal;
        dVal = opts.description ?? "";
      }
      const kStr = _String(kVal || "");
      if (kStr && !opts?.allowDuplicate && storyCards.some((c) => _String(c.keys || "") === kStr)) {
        return false;
      }
      const card = makeCompatCard({
        id: _Math_random().toString(16).slice(2, 12),
        title: _String(tiVal || kStr || "Card"),
        type: _String(tVal || "Custom"),
        keys: kStr,
        entry: _String(eVal || ""),
        description: _String(dVal || ""),
      });
      storyCards.push(card);
      return opts && opts.returnCard ? card : storyCards.length - 1;
    };

    const updateStoryCard = (index, keys, entry, type, title, description) => {
      const i = _Number(index);
      if (!_Number_isInteger(i) || i < 0 || i >= storyCards.length) {
        throw new Error("Story card index out of range: " + index);
      }
      const c = storyCards[i];
      if (keys && typeof keys === "object" && !_Array_isArray(keys)) {
        const patch = keys;
        if (patch.keys !== undefined) c.keys = _String(patch.keys);
        if (patch.entry !== undefined) c.entry = _String(patch.entry);
        else if (patch.value !== undefined) c.value = _String(patch.value);
        if (patch.type !== undefined) c.type = _String(patch.type);
        else if (patch.card_type !== undefined) c.type = _String(patch.card_type);
        if (patch.title !== undefined) c.title = _String(patch.title);
        if (patch.description !== undefined) c.description = _String(patch.description);
        return true;
      }
      if (keys !== undefined) c.keys = _String(keys);
      if (entry !== undefined) c.entry = _String(entry);
      if (type !== undefined) c.type = _String(type);
      if (title !== undefined) c.title = _String(title);
      if (description !== undefined) c.description = _String(description);
      return true;
    };

    const removeStoryCard = (index) => {
      const i = _Number(index);
      if (!_Number_isInteger(i) || i < 0 || i >= storyCards.length) {
        throw new Error("Story card index out of range: " + index);
      }
      storyCards.splice(i, 1);
      return true;
    };

    globalThis.text = input.text;
    globalThis.stop = _Boolean(input.stop);
    globalThis.state = initState;
    globalThis.info = input.info && typeof input.info === "object" ? input.info : {};
    globalThis.history = _Array_isArray(input.history) ? input.history : [];
    globalThis.storyCards = storyCards;
    globalThis.worldInfo = storyCards;
    globalThis.quests = _Array_isArray(input.quests) ? input.quests : [];
    globalThis.console = sandboxConsole;
    globalThis.sandboxConsole = sandboxConsole;
    globalThis.log = sandboxConsole.log;
    globalThis.addStoryCard = addStoryCard;
    globalThis.addWorldEntry = addStoryCard;
    globalThis.updateStoryCard = updateStoryCard;
    globalThis.updateWorldEntry = updateStoryCard;
    globalThis.removeStoryCard = removeStoryCard;
    globalThis.removeWorldEntry = removeStoryCard;
  };

  const cleanupMemory = () => {
    if (
      !hadInitialMemory
      && globalThis.state
      && typeof globalThis.state === "object"
      && globalThis.state.memory !== null
      && typeof globalThis.state.memory === "object"
      && _Object_keys(globalThis.state.memory).length === 0
    ) {
      delete globalThis.state.memory;
    }
  };

  const serializeCardsSafe = (cards) => {
    if (!_Array_isArray(cards)) return [];
    const out = [];
    for (let i = 0; i < cards.length; i++) {
      const c = cards[i];
      if (c && typeof c === "object") {
        out.push(serializeCompatCard(c));
      }
    }
    return out;
  };

  const finish = (result) => {
    let outText = globalThis.text;
    let stop = _Boolean(globalThis.stop);
    if (result && typeof result === "object" && !_Array_isArray(result)) {
      const keys = _Object_keys(result);
      const isModifierReturn = keys.length > 0 && keys.every((k) => k === "text" || k === "stop");
      if (isModifierReturn) {
        if ("text" in result) outText = result.text;
        if ("stop" in result) stop = _Boolean(result.stop);
      }
    }
    cleanupMemory();
    return safeJsonStringify({
      ok: true,
      text: outText,
      stop,
      state: globalThis.state && typeof globalThis.state === "object" ? globalThis.state : {},
      storyCards: serializeCardsSafe(globalThis.storyCards),
      quests: _Array_isArray(globalThis.quests) ? globalThis.quests : [],
      logs,
    });
  };

  const fail = (errMsg) => {
    cleanupMemory();
    return safeJsonStringify({
      ok: false,
      error: _String(errMsg || "Script error"),
      text: origInputText,
      stop: false,
      state: globalThis.state && typeof globalThis.state === "object" ? globalThis.state : {},
      storyCards: serializeCardsSafe(globalThis.storyCards),
      quests: _Array_isArray(globalThis.quests) ? globalThis.quests : [],
      logs,
    });
  };

  return [init, finish, fail];
})();
`;

const _ownStringProp = (obj, key) => {
  const desc = Object.getOwnPropertyDescriptor(obj, key);
  return desc && "value" in desc && typeof desc.value === "string" ? desc.value : "";
};

const safeErrorText = (err) => {
  try {
    if (typeof err === "string") return err.slice(0, 2000);
    if (typeof err === "number" || typeof err === "boolean" || err == null) return String(err);
    if (typeof err === "object" && !util.types.isProxy(err)) {
      const ownStack = _ownStringProp(err, "stack");
      if (ownStack) {
        return ownStack.split("\n").slice(0, 4).join("\n").slice(0, 2000);
      }
      let nameVal = _ownStringProp(err, "name");
      const msgVal = _ownStringProp(err, "message");
      if (!nameVal && util.types.isNativeError(err)) {
        const proto = Object.getPrototypeOf(err);
        if (proto && typeof proto === "object" && !util.types.isProxy(proto)) {
          nameVal = _ownStringProp(proto, "name");
        }
      }
      if (nameVal || msgVal) {
        const combined = nameVal && msgVal ? `${nameVal}: ${msgVal}` : (nameVal || msgVal);
        return combined.slice(0, 2000);
      }
    }
    return "Script execution error";
  } catch {
    return "Script execution error";
  }
};

process.stdin.on("end", () => {
  const rawInput = Buffer.concat(stdinChunks, stdinBytes).toString("utf8");
  let input;
  try {
    input = JSON.parse(rawInput);
  } catch (err) {
    process.stderr.write("Invalid input JSON: " + safeErrorText(err) + "\n");
    process.exit(1);
  }

  const ctx = vm.createContext(Object.create(null), {
    codeGeneration: { strings: false, wasm: false },
    microtaskMode: "afterEvaluate",
  });
  let guestInit;
  let guestFinish;
  let guestFail;
  try {
    [guestInit, guestFinish, guestFail] = vm.runInContext(GUEST_BOOTSTRAP_JS, ctx, {
      timeout: 1000,
      filename: "bootstrap.js",
      displayErrors: false,
    });
    const guestPayloadJson = JSON.stringify({
      text: input.text,
      stop: input.stop,
      state: input.state,
      info: input.info,
      history: input.history,
      storyCards: input.storyCards,
      quests: input.quests,
    });
    guestInit(guestPayloadJson);
  } catch (err) {
    process.stdout.write(JSON.stringify({
      ok: false,
      error: safeErrorText(err),
      text: input.text,
      stop: false,
      state: input.state && typeof input.state === "object" ? input.state : {},
      storyCards: Array.isArray(input.storyCards) ? input.storyCards : [],
      quests: Array.isArray(input.quests) ? input.quests : [],
      logs: [],
    }));
    return;
  }

  const writeBoundedOutput = (jsonStr) => {
    const out = String(jsonStr || "");
    if (Buffer.byteLength(out, "utf8") > MAX_STDOUT_BYTES) {
      process.stdout.write(JSON.stringify({
        ok: false,
        error: "Script output exceeded size limit",
        text: input.text,
        stop: false,
        state: input.state && typeof input.state === "object" ? input.state : {},
        storyCards: Array.isArray(input.storyCards) ? input.storyCards : [],
        quests: Array.isArray(input.quests) ? input.quests : [],
        logs: [],
      }));
      return;
    }
    process.stdout.write(out);
  };

  try {
    if (input.library && String(input.library).trim()) {
      vm.runInContext(String(input.library), ctx, {
        timeout: 2500,
        filename: "library.js",
        displayErrors: false,
      });
    }
    const result = vm.runInContext(String(input.code), ctx, {
      timeout: 3000,
      filename: `${input.hook || "hook"}.js`,
      displayErrors: false,
    });
    writeBoundedOutput(guestFinish(result));
  } catch (err) {
    try {
      writeBoundedOutput(guestFail(safeErrorText(err)));
    } catch {
      process.stdout.write(JSON.stringify({
        ok: false,
        error: safeErrorText(err),
        text: input.text,
        stop: false,
        state: input.state && typeof input.state === "object" ? input.state : {},
        storyCards: Array.isArray(input.storyCards) ? input.storyCards : [],
        quests: Array.isArray(input.quests) ? input.quests : [],
        logs: [],
      }));
    }
  }
});
"""


def run_js_hook(
    *,
    hook: str,
    code: str,
    library: str = "",
    text: str | None = "",
    state: dict[str, Any] | None = None,
    info: dict[str, Any] | None = None,
    history: list[dict[str, Any]] | None = None,
    story_cards: list[dict[str, Any]] | None = None,
    quests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute a single AI Dungeon-compatible JS modifier hook in an isolated Node vm."""
    if not code or not code.strip():
        return {
            "ok": True,
            "text": text,
            "stop": False,
            "state": state if state is not None else {},
            "storyCards": story_cards if story_cards is not None else [],
            "quests": quests if quests is not None else [],
            "logs": [],
        }

    payload = {
        "hook": hook,
        "code": code,
        "library": library or "",
        "text": text,
        "state": state if state is not None else {},
        "info": info if info is not None else {},
        "history": history if history is not None else [],
        "storyCards": story_cards if story_cards is not None else [],
        "quests": quests if quests is not None else [],
    }

    node_bin = shutil.which("node") or "node"
    try:
        proc = subprocess.run(
            [node_bin, "--permission", "--max-old-space-size=128", "-e", NODE_SANDBOX_SCRIPT],
            input=json.dumps(payload).encode("utf-8"),
            text=False,
            capture_output=True,
            timeout=8.0,
            env={},
            preexec_fn=_apply_sandbox_rlimits if _resource is not None else None,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": f"Script '{hook}' timed out.",
            "text": text,
            "stop": False,
            "state": payload["state"],
            "storyCards": payload["storyCards"],
            "quests": payload["quests"],
            "logs": [f"[error] Script '{hook}' timed out"],
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Failed to execute Node script runner: {e}",
            "text": text,
            "stop": False,
            "state": payload["state"],
            "storyCards": payload["storyCards"],
            "quests": payload["quests"],
            "logs": [f"[error] {e}"],
        }

    MAX_SCRIPT_STDOUT_BYTES = 8 * 1024 * 1024
    raw_stdout = proc.stdout or b""
    raw_stderr = proc.stderr or b""
    stdout_bytes = (
        bytes(raw_stdout)
        if isinstance(raw_stdout, (bytes, bytearray))
        else str(raw_stdout).encode("utf-8", errors="replace")
    )
    stderr_bytes = (
        bytes(raw_stderr)
        if isinstance(raw_stderr, (bytes, bytearray))
        else str(raw_stderr).encode("utf-8", errors="replace")
    )
    if proc.returncode != 0 and not stdout_bytes.strip():
        err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()[:2000]
        return {
            "ok": False,
            "error": err_msg or f"Node exited with code {proc.returncode}",
            "text": text,
            "stop": False,
            "state": payload["state"],
            "storyCards": payload["storyCards"],
            "quests": payload["quests"],
            "logs": [f"[error] {err_msg}"],
        }

    if len(stdout_bytes) > MAX_SCRIPT_STDOUT_BYTES:
        return {
            "ok": False,
            "error": "Script output exceeded size limit",
            "text": text,
            "stop": False,
            "state": payload["state"],
            "storyCards": payload["storyCards"],
            "quests": payload["quests"],
            "logs": ["[error] Script output exceeded size limit"],
        }

    try:
        parsed = json.loads(stdout_bytes.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("Script runner returned non-object JSON")
        return parsed
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
        return {
            "ok": False,
            "error": f"Invalid output from script runner: {e}",
            "text": text,
            "stop": False,
            "state": payload["state"],
            "storyCards": payload["storyCards"],
            "quests": payload["quests"],
            "logs": [f"[error] {e}"],
        }
