import dns from "node:dns";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const SHORT_ID_RE = /^[A-Za-z0-9_-]{6,32}$/;
const ALLOWED_AIDUNGEON_HOSTS = new Set([
  "aidungeon.com",
  "www.aidungeon.com",
  "play.aidungeon.com",
]);
const MAX_BUDGET_MS = 180000;
const MAX_OUTPUT_BYTES = 16 * 1024 * 1024;

export function isAidungeonGraphqlUrl(rawUrl) {
  try {
    const u = new URL(rawUrl);
    return (
      u.protocol === "https:" &&
      u.hostname === "api.aidungeon.com" &&
      (u.pathname === "/graphql" || u.pathname.startsWith("/graphql/"))
    );
  } catch {
    return false;
  }
}

function isPrivateIpv4(ip) {
  const parts = ip.split(".").map((p) => Number(p));
  if (parts.length !== 4 || parts.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) {
    return true;
  }
  const [a, b] = parts;
  if (a === 0 || a === 10 || a === 127) return true;
  if (a === 169 && b === 254) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a === 192 && b === 168) return true;
  if (a === 100 && b >= 64 && b <= 127) return true;
  if (a >= 224) return true;
  return false;
}

function isBlockedIp(rawIp) {
  const ip = String(rawIp || "").split("%")[0].trim().toLowerCase();
  const ipVer = net.isIP(ip);
  if (ipVer === 4) {
    return isPrivateIpv4(ip);
  }
  if (ipVer === 6) {
    if (ip === "::" || ip === "::1") return true;
    const mapped = ip.match(/^::ffff:(\d+\.\d+\.\d+\.\d+)$/i);
    if (mapped) return isPrivateIpv4(mapped[1]);
    if (ip.startsWith("::ffff:")) return true;
    if (/^(fc|fd)[0-9a-f]{2}:/i.test(ip) || /^fe[89ab][0-9a-f]:/i.test(ip)) return true;
    if (/^ff[0-9a-f]{2}:/i.test(ip)) return true;
    if (/^100::/i.test(ip)) return true;
    // NAT64 well-known prefix (64:ff9b::/96), 6to4 (2002::/16), Teredo (2001::/32)
    if (/^64:ff9b:/i.test(ip) || /^2002:/i.test(ip) || /^2001:0{0,4}:/i.test(ip)) return true;
    return false;
  }
  return true;
}

export function isBlockedRequestUrl(rawUrl) {
  let u;
  try {
    u = new URL(rawUrl);
  } catch {
    return true;
  }
  if (u.protocol === "data:" || u.protocol === "blob:") return false;
  if (u.protocol !== "https:" && u.protocol !== "http:") return true;
  const host = u.hostname.replace(/^\[|\]$/g, "").replace(/\.+$/, "").toLowerCase();
  if (!host) return true;
  if (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host.endsWith(".local") ||
    host.endsWith(".internal")
  ) {
    return true;
  }
  const ipVer = net.isIP(host);
  if (ipVer === 4 || ipVer === 6) {
    return isBlockedIp(host);
  }
  if (/^(0x[0-9a-f]+|0[0-7]+|\d+)$/i.test(host)) return true;
  return false;
}

export async function isBlockedRequestUrlAsync(rawUrl) {
  if (isBlockedRequestUrl(rawUrl)) return true;
  let u;
  try {
    u = new URL(rawUrl);
  } catch {
    return true;
  }
  if (u.protocol === "data:" || u.protocol === "blob:") return false;
  const host = u.hostname.replace(/^\[|\]$/g, "").replace(/\.+$/, "").toLowerCase();
  if (net.isIP(host)) return isBlockedIp(host);
  try {
    const records = await dns.promises.lookup(host, { all: true });
    if (!Array.isArray(records) || records.length === 0) return true;
    return records.some((rec) => isBlockedIp(rec.address));
  } catch {
    return true;
  }
}

function loadPlaywright() {
  const candidates = ["playwright", "playwright-core"];
  for (const pkg of candidates) {
    try {
      return require(pkg);
    } catch {
      // try npx cache
    }
  }
  const npxDir = path.join(os.homedir(), ".npm", "_npx");
  const myUid = typeof process.getuid === "function" ? process.getuid() : null;
  if (fs.existsSync(npxDir)) {
    for (const entry of fs.readdirSync(npxDir)) {
      for (const pkg of candidates) {
        const pkgPath = path.join(npxDir, entry, "node_modules", pkg);
        if (fs.existsSync(pkgPath)) {
          try {
            if (myUid !== null && fs.statSync(pkgPath).uid !== myUid) continue;
            return require(pkgPath);
          } catch {
            // continue searching
          }
        }
      }
    }
  }
  throw new Error(
    "Playwright Node package not found. Run: npm install playwright && npx playwright install firefox"
  );
}

function findCachedFirefoxExecutable() {
  const cacheRoot = path.join(os.homedir(), ".cache", "ms-playwright");
  if (!fs.existsSync(cacheRoot)) return undefined;
  const dirs = fs
    .readdirSync(cacheRoot)
    .filter((d) => d.startsWith("firefox-"))
    .sort()
    .reverse();
  for (const dir of dirs) {
    const exe = path.join(cacheRoot, dir, "firefox", "firefox");
    if (fs.existsSync(exe)) return exe;
  }
  return undefined;
}

export function extractShortId(input) {
  const raw = String(input || "").trim();
  if (!raw) return "";
  if (SHORT_ID_RE.test(raw)) return raw;
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    return "";
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return "";
  if (!ALLOWED_AIDUNGEON_HOSTS.has(parsed.hostname.toLowerCase())) return "";
  const m = parsed.pathname.match(/\/scenario\/([A-Za-z0-9_-]+)/);
  return m && SHORT_ID_RE.test(m[1]) ? m[1] : "";
}

async function collectScenarioGraphql(page, steps, onScenario, deadline = Infinity) {
  const onResponse = async (resp) => {
    if (!isAidungeonGraphqlUrl(resp.url()) || resp.status() !== 200) return;
    try {
      const json = await resp.json();
      const items = Array.isArray(json) ? json : [json];
      for (const item of items) {
        const sc = item?.data?.scenario;
        if (sc) onScenario(sc);
      }
    } catch {
      // ignore non-JSON responses
    }
  };

  page.on("response", onResponse);
  try {
    for (const step of steps) {
      const rem = deadline - Date.now();
      if (rem <= 0) break;
      await page.goto(step.url, {
        waitUntil: "domcontentloaded",
        timeout: Math.max(1000, Math.min(step.navTimeout, rem)),
      });
      const waitStart = Date.now();
      while (!step.isDone() && Date.now() - waitStart < step.pollTimeout && Date.now() < deadline) {
        await page.waitForTimeout(step.pollInterval);
      }
    }
  } finally {
    page.off("response", onResponse);
  }
}

function mergeScenarioChunk(prev, next) {
  if (!prev) return { ...next };
  const merged = { ...prev, ...next };
  if (prev.state || next.state) {
    merged.state = { ...(prev.state || {}), ...(next.state || {}) };
  }
  for (const key of ["storyCards", "inheritedStoryCards", "options"]) {
    if (!Array.isArray(next[key]) && Array.isArray(prev[key])) {
      merged[key] = prev[key];
    }
  }
  return merged;
}

async function fetchScenarioGraphql(page, shortId, deadline = Infinity) {
  if (!SHORT_ID_RE.test(String(shortId))) {
    throw new Error("Invalid scenario shortId.");
  }
  let details = null;
  let playScenario = null;

  await collectScenarioGraphql(
    page,
    [
      {
        url: `https://play.aidungeon.com/scenario/${shortId}/scenario?published=true`,
        navTimeout: 30000,
        pollTimeout: 15000,
        pollInterval: 250,
        isDone: () => Boolean(details),
      },
      {
        url: `https://play.aidungeon.com/scenario/${shortId}/scenario/play?published=true`,
        navTimeout: 30000,
        pollTimeout: 20000,
        pollInterval: 250,
        isDone: () =>
          Boolean(
            playScenario &&
              playScenario.state &&
              (Array.isArray(playScenario.storyCards) || Array.isArray(playScenario.inheritedStoryCards))
          ),
      },
    ],
    (sc) => {
      if (sc.shortId && sc.shortId !== shortId) return;
      if (sc.title !== undefined || sc.tags !== undefined) {
        details = mergeScenarioChunk(details, sc);
      }
      if (
        sc.state &&
        (sc.state.plotEssentials !== undefined ||
          sc.state.authorsNote !== undefined ||
          sc.state.instructions !== undefined ||
          sc.storyCards !== undefined ||
          sc.inheritedStoryCards !== undefined ||
          sc.options !== undefined)
      ) {
        playScenario = mergeScenarioChunk(playScenario, sc);
      }
    },
    deadline
  );

  return { details, playScenario };
}

async function fetchOptionScenario(page, shortId, deadline = Infinity) {
  if (!SHORT_ID_RE.test(String(shortId))) return null;
  let playScenario = null;
  await collectScenarioGraphql(
    page,
    [
      {
        url: `https://play.aidungeon.com/scenario/${shortId}/option/play?published=true`,
        navTimeout: 25000,
        pollTimeout: 12000,
        pollInterval: 200,
        isDone: () =>
          Boolean(
            playScenario &&
              playScenario.state &&
              (Array.isArray(playScenario.storyCards) || Array.isArray(playScenario.inheritedStoryCards))
          ),
      },
    ],
    (sc) => {
      if (sc.shortId === shortId && (sc.state || sc.storyCards !== undefined || sc.inheritedStoryCards !== undefined)) {
        playScenario = mergeScenarioChunk(playScenario, sc);
      }
    },
    deadline
  );
  return playScenario;
}

function dedupeStoryCards(cards) {
  const out = [];
  const seenIds = new Set();
  const seenBodies = new Set();
  for (const c of cards) {
    if (!c || c.deletedAt) continue;
    const cid = c.id != null ? String(c.id).trim() : "";
    const keys = String(c.keys || "").trim().toLowerCase();
    const entry = String(c.entry || "").trim();
    if (cid && seenIds.has(cid)) continue;
    const bodyKey = `${keys}\0${entry}`;
    if ((keys || entry) && seenBodies.has(bodyKey)) continue;
    if (cid) seenIds.add(cid);
    if (keys || entry) seenBodies.add(bodyKey);
    out.push(c);
  }
  return out;
}

async function hydrateOptionsTree(page, options, visited, budget, depth = 0, parentId = null) {
  if (!Array.isArray(options) || !options.length) return [];
  if (depth > 8) {
    budget.truncated = (budget.truncated || 0) + options.length;
    return [];
  }
  const hasParentLinks =
    parentId !== null && options.some((o) => o && !o.deletedAt && o.parentScenarioId !== undefined);
  const directOptions = hasParentLinks
    ? options.filter((o) => o && !o.deletedAt && String(o.parentScenarioId || "") === String(parentId))
    : options;
  const out = [];
  for (const opt of directOptions) {
    if (!opt || opt.deletedAt) continue;
    const optShortId = String(opt.shortId || "").trim();
    if (!SHORT_ID_RE.test(optShortId)) continue;
    if (parentId !== null && String(opt.id || "") === String(parentId)) continue;
    if (visited.has(optShortId)) continue;
    if (budget.count >= budget.max || (budget.deadline && Date.now() >= budget.deadline)) {
      budget.truncated = (budget.truncated || 0) + 1;
      out.push({
        id: String(opt.id || optShortId),
        label: String(opt.title || "Option"),
      });
      continue;
    }
    visited.add(optShortId);
    budget.count += 1;
    let optPlay = null;
    try {
      optPlay = await fetchOptionScenario(page, optShortId, budget.deadline || Infinity);
    } catch {
      budget.failed = (budget.failed || 0) + 1;
    }
    const optState = optPlay?.state || {};
    const subOpts = Array.isArray(optPlay?.options) ? optPlay.options : [];
    const childParentId = optPlay?.id ?? opt.id ?? null;
    const childChoices = subOpts.length
      ? await hydrateOptionsTree(page, subOpts, visited, budget, depth + 1, childParentId)
      : [];
    const cards = dedupeStoryCards([
      ...(Array.isArray(optPlay?.inheritedStoryCards) ? optPlay.inheritedStoryCards : []),
      ...(Array.isArray(optPlay?.storyCards) ? optPlay.storyCards : []),
    ]);

    out.push({
      id: String(opt.id || optShortId),
      label: String(opt.title || "Option"),
      description: String(optPlay?.description || opt.description || ""),
      opening: String(optState.prompt || ""),
      plot_essentials: String(optState.plotEssentials || optState.memory || ""),
      ai_instructions:
        typeof optState.instructions === "object"
          ? String(optState.instructions?.scenario || optState.instructions?.text || "")
          : String(optState.instructions || ""),
      story_summary: String(optState.storySummary || ""),
      authors_note: String(optState.authorsNote || ""),
      third_person: typeof optPlay?.thirdPerson === "boolean" ? optPlay.thirdPerson : null,
      character_name: String(optState.characterName || ""),
      story_cards: cards,
      choices: childChoices,
    });
  }
  return out;
}

async function main() {
  const inputUrl = process.argv[2] || "";
  const shortId = extractShortId(inputUrl);
  if (!shortId) {
    console.error("Invalid AI Dungeon scenario URL or shortId.");
    process.exit(2);
  }

  const { firefox } = loadPlaywright();
  const executablePath = findCachedFirefoxExecutable();
  const launchOpts = { headless: true };
  if (executablePath) {
    launchOpts.executablePath = executablePath;
  }

  const rawBudget = Number(process.env.IMPORT_TIMEOUT_MS);
  const budgetMs = Math.min(
    MAX_BUDGET_MS,
    Math.max(10000, Number.isFinite(rawBudget) && rawBudget > 0 ? rawBudget : 65000)
  );
  const deadline = Date.now() + budgetMs;

  const browser = await firefox.launch(launchOpts);
  let closed = false;
  const closeBrowser = async () => {
    if (closed) return;
    closed = true;
    try {
      await browser.close();
    } catch {
      // ignore
    }
  };
  const onSignal = async () => {
    await closeBrowser();
    process.exit(1);
  };
  process.once("SIGTERM", onSignal);
  process.once("SIGINT", onSignal);
  const watchdog = setTimeout(async () => {
    console.error(`Timed out exceeding overall import budget (${budgetMs}ms).`);
    await closeBrowser();
    process.exit(1);
  }, budgetMs);
  watchdog.unref?.();

  try {
    const context = await browser.newContext();
    await context.route("**/*", async (route) => {
      if (await isBlockedRequestUrlAsync(route.request().url())) {
        return route.abort("blockedbyclient");
      }
      return route.continue();
    });
    const page = await context.newPage();

    const { details, playScenario } = await fetchScenarioGraphql(page, shortId, deadline);
    if (!playScenario && !details) {
      throw new Error("Timed out waiting for AI Dungeon scenario data.");
    }

    const base = playScenario || details || {};
    const options = Array.isArray(base.options) ? base.options : [];
    const budget = { count: 0, max: 100, truncated: 0, failed: 0, deadline };
    const hydratedOptions = await hydrateOptionsTree(
      page,
      options,
      new Set([shortId]),
      budget,
      0,
      base.id ?? null
    );

    const mergedScenario = {
      ...(details || {}),
      ...(playScenario || {}),
      state: {
        ...(details?.state || {}),
        ...(playScenario?.state || {}),
      },
      options: hydratedOptions,
    };

    const output = {
      details: details || {},
      scenario: mergedScenario,
      meta: {
        fetched_options: budget.count,
        truncated_options: budget.truncated,
        failed_options: budget.failed,
      },
    };
    const serialized = JSON.stringify(output);
    if (Buffer.byteLength(serialized, "utf8") > MAX_OUTPUT_BYTES) {
      throw new Error("Imported scenario payload exceeds size limit.");
    }
    process.stdout.write(serialized);
  } finally {
    clearTimeout(watchdog);
    process.off("SIGTERM", onSignal);
    process.off("SIGINT", onSignal);
    await closeBrowser();
  }
}

function isMainEntrypoint() {
  if (!process.argv[1]) return false;
  try {
    return fs.realpathSync(fileURLToPath(import.meta.url)) === fs.realpathSync(process.argv[1]);
  } catch {
    return path.resolve(fileURLToPath(import.meta.url)) === path.resolve(process.argv[1]);
  }
}

if (isMainEntrypoint()) {
  main().catch((err) => {
    console.error(err?.message || String(err));
    process.exit(1);
  });
}
