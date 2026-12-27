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
const MAX_BUDGET_MS = 120000;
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

export function isBlockedRequestUrl(rawUrl) {
  let u;
  try {
    u = new URL(rawUrl);
  } catch {
    return true;
  }
  if (u.protocol === "data:" || u.protocol === "blob:") return false;
  if (u.protocol !== "https:" && u.protocol !== "http:") return true;
  const host = u.hostname.replace(/^\[|\]$/g, "").toLowerCase();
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
  if (ipVer === 4) {
    return isPrivateIpv4(host);
  }
  if (ipVer === 6) {
    if (host === "::" || host === "::1") return true;
    const mapped = host.match(/^::ffff:(\d+\.\d+\.\d+\.\d+)$/i);
    if (mapped) return isPrivateIpv4(mapped[1]);
    if (host.startsWith("::ffff:")) return true;
    if (/^(fc|fd)[0-9a-f]{2}:/i.test(host) || /^fe[89ab][0-9a-f]:/i.test(host)) return true;
    return false;
  }
  if (/^(0x[0-9a-f]+|0[0-7]+|\d+)$/i.test(host)) return true;
  return false;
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

async function fetchScenarioGraphql(page, shortId, deadline = Infinity) {
  if (!SHORT_ID_RE.test(String(shortId))) {
    throw new Error("Invalid scenario shortId.");
  }
  let details = null;
  let playScenario = null;

  const onResponse = async (resp) => {
    if (!isAidungeonGraphqlUrl(resp.url())) return;
    if (resp.status() !== 200) return;
    try {
      const json = await resp.json();
      const items = Array.isArray(json) ? json : [json];
      for (const item of items) {
        const sc = item?.data?.scenario;
        if (!sc || (sc.shortId && sc.shortId !== shortId)) continue;
        if (sc.title !== undefined || sc.tags !== undefined) {
          details = { ...(details || {}), ...sc };
        }
        if (
          sc.state &&
          (sc.state.plotEssentials !== undefined ||
            sc.state.authorsNote !== undefined ||
            sc.state.instructions !== undefined ||
            sc.storyCards !== undefined)
        ) {
          playScenario = sc;
        }
      }
    } catch {
      // ignore non-JSON responses
    }
  };

  page.on("response", onResponse);
  try {
    const rem1 = deadline - Date.now();
    if (rem1 <= 0) return { details, playScenario };
    await page.goto(
      `https://play.aidungeon.com/scenario/${shortId}/scenario?published=true`,
      { waitUntil: "domcontentloaded", timeout: Math.max(1000, Math.min(30000, rem1)) }
    );
    const waitStart = Date.now();
    while (!details && Date.now() - waitStart < 15000 && Date.now() < deadline) {
      await page.waitForTimeout(250);
    }

    const rem2 = deadline - Date.now();
    if (rem2 <= 0) return { details, playScenario };
    await page.goto(
      `https://play.aidungeon.com/scenario/${shortId}/scenario/play?published=true`,
      { waitUntil: "domcontentloaded", timeout: Math.max(1000, Math.min(30000, rem2)) }
    );
    const playStart = Date.now();
    while (!playScenario && Date.now() - playStart < 20000 && Date.now() < deadline) {
      await page.waitForTimeout(250);
    }
  } finally {
    page.off("response", onResponse);
  }

  return { details, playScenario };
}

async function fetchOptionScenario(page, shortId, deadline = Infinity) {
  if (!SHORT_ID_RE.test(String(shortId))) return null;
  const rem = deadline - Date.now();
  if (rem <= 0) return null;
  let playScenario = null;
  const onResponse = async (resp) => {
    if (!isAidungeonGraphqlUrl(resp.url()) || resp.status() !== 200) return;
    try {
      const json = await resp.json();
      const items = Array.isArray(json) ? json : [json];
      for (const item of items) {
        const sc = item?.data?.scenario;
        if (sc && sc.shortId === shortId && sc.state) {
          playScenario = sc;
        }
      }
    } catch {
      // ignore
    }
  };
  page.on("response", onResponse);
  try {
    await page.goto(
      `https://play.aidungeon.com/scenario/${shortId}/option/play?published=true`,
      { waitUntil: "domcontentloaded", timeout: Math.max(1000, Math.min(25000, rem)) }
    );
    const start = Date.now();
    while (!playScenario && Date.now() - start < 12000 && Date.now() < deadline) {
      await page.waitForTimeout(200);
    }
  } finally {
    page.off("response", onResponse);
  }
  return playScenario;
}

async function hydrateOptionsTree(page, options, visited, budget, depth = 0) {
  if (!Array.isArray(options) || depth > 4) return [];
  const out = [];
  for (const opt of options.slice(0, 15)) {
    if (!opt || opt.deletedAt) continue;
    const optShortId = String(opt.shortId || "").trim();
    if (!SHORT_ID_RE.test(optShortId)) continue;
    if (visited.has(optShortId) || budget.count >= budget.max || (budget.deadline && Date.now() >= budget.deadline)) {
      out.push({
        id: String(opt.id || optShortId),
        shortId: optShortId,
        label: String(opt.title || "Option"),
        title: String(opt.title || "Option"),
      });
      continue;
    }
    visited.add(optShortId);
    budget.count += 1;
    let optPlay = null;
    try {
      optPlay = await fetchOptionScenario(page, optShortId, budget.deadline || Infinity);
    } catch {
      // continue with basic option info
    }
    const optState = optPlay?.state || {};
    const subOpts = Array.isArray(optPlay?.options) ? optPlay.options : [];
    const childChoices = subOpts.length
      ? await hydrateOptionsTree(page, subOpts, visited, budget, depth + 1)
      : [];
    const cards = [
      ...(Array.isArray(optPlay?.inheritedStoryCards) ? optPlay.inheritedStoryCards : []),
      ...(Array.isArray(optPlay?.storyCards) ? optPlay.storyCards : []),
    ].filter((c) => c && !c.deletedAt);

    out.push({
      id: String(opt.id || optShortId),
      shortId: optShortId,
      label: String(opt.title || "Option"),
      title: String(opt.title || "Option"),
      opening: String(optState.prompt || ""),
      plot_essentials: String(optState.plotEssentials || optState.memory || ""),
      ai_instructions:
        typeof optState.instructions === "object"
          ? String(optState.instructions?.scenario || optState.instructions?.text || "")
          : String(optState.instructions || ""),
      story_summary: String(optState.storySummary || ""),
      authors_note: String(optState.authorsNote || ""),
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
    await context.route("**/*", (route) => {
      if (isBlockedRequestUrl(route.request().url())) {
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
    const hydratedOptions = await hydrateOptionsTree(
      page,
      options,
      new Set([shortId]),
      { count: 0, max: 30, deadline },
      0
    );

    const mergedScenario = {
      ...(details || {}),
      ...(playScenario || {}),
      state: {
        ...(details?.state || {}),
        ...(playScenario?.state || {}),
      },
      options: hydratedOptions.length ? hydratedOptions : options,
    };

    const output = {
      details: details || {},
      scenario: mergedScenario,
      state: mergedScenario.state || {},
      storyCards: mergedScenario.storyCards || [],
      inheritedStoryCards: mergedScenario.inheritedStoryCards || [],
      options: mergedScenario.options || [],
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
