/** The screen named "Stock between branches" must let somebody move stock
 *  between branches, and both shops must be able to get the paperwork.
 *
 *  WHAT WAS WRONG, WHICH IS WORTH STATING BECAUSE IT WAS INVISIBLE
 *
 *  Every part of an inter-branch transfer had a home. The list was here, the
 *  sender's approval was here, counting in was a click away, the differences
 *  were a click away. Starting one was not anywhere on this page - the only
 *  route to `RaiseTransferNote` was a button on the Branches screen, which is
 *  a manager's screen and which a cashier generally cannot open at all.
 *
 *  So `stock.request_transfer` - the capability written for "somebody at a
 *  till with a patient in front of them and an empty shelf", granted all the
 *  way down to cashier and assistant on purpose - opened no door. The
 *  capability worked, the page that uses it worked, and nothing connected
 *  them. That is the worst shape for a missing feature: nothing is broken,
 *  no error is raised, and the people it was built for simply never find it.
 *
 *  AND THE PAPER ONLY EXISTED FOR ONE OF THE TWO SHOPS
 *
 *  `printTransferNote` and `printReceiptNote` were both reachable only from
 *  the RECEIVING branch's count sheet. The shop whose stock had left was the
 *  only party to a two-sided record with no copy of it - and a transfer is
 *  precisely the document two shops argue about weeks later.
 *
 *      node qa/a-transfer-can-be-started-where-it-is-listed.mjs
 *      node qa/a-transfer-can-be-started-where-it-is-listed.mjs --plant
 */
import { build } from "esbuild";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = new URL("..", import.meta.url).pathname
  .replace(/^\/([A-Za-z]:)/, "$1");
const FEED = join(ROOT, "frontend", "src", "pages", "TransferFeed.tsx");
const DOCS = join(ROOT, "frontend", "src", "transferDocuments.ts");
const NAV = join(ROOT, "frontend", "src", "components", "Layout.tsx");
const COUNT = join(ROOT, "frontend", "src", "pages", "CountTransferIn.tsx");

const read = async (path) =>
  (await readFile(path, "utf8")).split("\r\n").join("\n");

/** ---------------------------------------------------------------- the page
 *
 *  Source assertions, because the thing being checked is whether a control
 *  EXISTS and which capability opens it. Rendering the feed needs a router, a
 *  session, a toast host and an API answering four endpoints, and a harness
 *  that mocks all four proves that the harness is wired up.
 */
function pageFaults(feed, nav, docs, count) {
  const found = [];

  // ----------------------------------------------- somebody can start one
  // THE CONDITION ONLY, NOT THE WHOLE BLOCK.
  //
  // The button's own label reads `{maySend ? "Send stock" : "Ask for stock"}`,
  // so a test for "does this mention a capability" applied to the whole
  // `primary={…}` expression passes even when the condition is `false` - the
  // capability is in the label. Matching up to the first `?` takes the
  // condition and nothing else.
  //
  // And `(?:^|\s)` because `/primary=\{/` alone also matches `xprimary={`,
  // which is how the plant that renames the prop went unnoticed.
  const primary = feed.match(/(?:^|\s)primary=\{([^?]*)\?/);
  if (!primary) {
    found.push("the transfer feed has no primary action, so the page named "
      + "\"Stock between branches\" offers no way to move stock between "
      + "branches. Starting one lived only on the Branches screen");
  } else if (!/mayAsk|maySend/.test(primary[1])) {
    // PRESENT IS NOT THE SAME AS OFFERED. `primary={false ? (…)}` satisfies
    // "the page has a primary action" and shows nobody a button - which is
    // indistinguishable, on screen, from the bug this change fixed. So the
    // rule is that the condition names a capability.
    found.push("the transfer feed's primary action is not conditioned on any "
      + "capability, so it is shown to nobody. A control that exists in the "
      + "source and renders for no one is the fault this page already had");
  }
  if (!/to="\/branches\/transfers\/new"/.test(feed)) {
    found.push("nothing on the transfer feed routes to "
      + "/branches/transfers/new, which is the page that raises a note");
  }

  // ------------------------------- and a till operator is one of them
  //
  // THE CAPABILITY, NOT THE ROLE. `permissions.py` decides which roles hold
  // `stock.request_transfer` and it currently reaches cashier and assistant;
  // this guard checks the page asks for the right capability, which stays
  // true if that list is ever tightened or widened.
  if (!/useCan\("stock\.request_transfer"\)/.test(feed)) {
    found.push("the transfer feed never asks whether this person may REQUEST "
      + "a transfer. `stock.request_transfer` exists for the person at a "
      + "till who can see another branch has stock, and it is granted down "
      + "to cashier - a page gated on `stock.transfer` alone hides the "
      + "feature from everybody it was written for");
  }
  if (/primary=\{maySend \?/.test(feed)
      || /primary=\{maySend &&/.test(feed)) {
    found.push("the start action is offered only to whoever may SEND. "
      + "Somebody who may only ask gets no button, which is the bug this "
      + "page already had");
  }

  // ------------------------------------------------ the nav lets them in
  const entry = nav.match(
    /\{ to: "\/branches\/transfers", label:[\s\S]{0,400}?\}/);
  if (!entry) {
    found.push("could not find the Branch transfers entry in the sidebar, so "
      + "this guard cannot say who may reach the page");
  } else if (!/stock\.request_transfer/.test(entry[0])) {
    found.push("the sidebar entry for Branch transfers does not admit "
      + "`stock.request_transfer`. The page is now where a transfer is "
      + "started, and the capability for starting one does not open it");
  }

  // ------------------------------------------- both documents, both sides
  for (const [which, label] of [["sent", "the IBT note"],
                                ["received", "the receipt"]]) {
    if (!new RegExp(`take\\(note, "${which}"\\)`).test(feed)) {
      found.push(`the transfer feed cannot produce ${label}. Both documents `
        + `were reachable only from the receiving branch's count sheet, so `
        + `the shop whose stock left had no copy of its own paperwork`);
    }
  }
  // NEITHER DOCUMENT MAY BE GATED ON DIRECTION. A note read from "Going out"
  // and the same note read from "Coming to us" must both print.
  const docButtons = feed.match(/documentsFor\(note\)\.\w+ &&[\s\S]{0,320}?\)\}/g)
    ?? [];
  for (const block of docButtons) {
    if (/way === "in"|way === "out"/.test(block)) {
      found.push("a document button is gated on the direction tab, so only "
        + "one of the two shops can take it - which is the whole fault this "
        + "change exists to fix");
    }
  }
  if (docButtons.length < 2) {
    found.push(`only ${docButtons.length} document button(s) found on the `
      + `feed; a transfer has two documents and each side may take either`);
  }

  // -------------------------------- the acts that were already here stay
  //
  // A page that gains a button and quietly loses the approval or the count
  // is a worse page. Named here so a later tidy-up cannot drop them.
  for (const [what, pattern] of [
    ["agreeing to send", /decide\(note, "agree"\)/],
    ["turning a request down", /decide\(note, "turn-down"\)/],
    ["counting a note in", /Count it in/],
    ["reaching the differences", /\/branches\/differences/],
  ]) {
    if (!pattern.test(feed)) {
      found.push(`${what} is no longer offered on the transfer feed. It was `
        + `there before this change and nothing replaced it`);
    }
  }

  // --------------------------- one document, built once, and DOWNLOADED
  //
  // This checked for a shared `toPaperNote` mapper, which was the browser
  // renderer's. Both documents are built on the server now and fetched as
  // files - asked for in these words: "the transfer note should be
  // downloadable not printed, goes the same for the reciept" - so the
  // property worth holding is that neither screen has gone back to
  // rendering its own.
  if (!/export function noteFilePath/.test(docs)) {
    found.push("there is no shared path to the transfer documents, so the "
      + "two screens that offer them can ask two different URLs");
  }
  for (const [file, where] of [[feed, "the transfer feed"],
                               [count, "the count screen"]]) {
    if (!/fetchFile\(noteFilePath\(/.test(file)) {
      found.push(`${where} does not download the documents. They were asked `
        + `for as files rather than prints: a document that can only be `
        + `printed is one somebody prints and scans back in to send it`);
    }
    if (/printTransferNote|printReceiptNote|transferPaper/.test(file)) {
      found.push(`${where} renders a transfer document in the browser `
        + `again. Two renderers for one document is how the printed copy `
        + `and the file come to disagree`);
    }
  }
  return found;
}

/** ------------------------------------------------- what the paper may claim
 *
 *  `documentsFor` is a pure function and is tested by running it, not by
 *  reading it.
 */
/** Everything `transferDocuments` imports, replaced by something inert. */
const STUB = {
  name: "stub-the-browser",
  setup(b) {
    b.onResolve({ filter: /^\.\/(api|letterhead)$/ },
                (a) => ({ path: a.path, namespace: "stub" }));
    b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
      contents: [
        "export const api = { get: async () => ({}) };",
      ].join("\n"),
      loader: "js",
    }));
  },
};

async function loadDocs(plant = null) {
  const dir = await mkdtemp(join(tmpdir(), "ibt-"));
  const out = join(dir, `d-${Math.random().toString(36).slice(2)}.mjs`);
  let entry = DOCS;
  let planted = null;
  if (plant) {
    const source = await read(DOCS);
    if (!source.includes(plant.from)) {
      await rm(dir, { recursive: true, force: true });
      throw new Error(`could not plant: ${plant.from.slice(0, 60)}`);
    }
    planted = join(ROOT, "frontend", "src",
                   `DELETE-ME-planted-transferDocuments-${process.pid}.ts`);
    await writeFile(planted, source.replace(plant.from, plant.to), "utf8");
    entry = planted;
  }
  let result;
  try {
    result = await build({
      entryPoints: [entry], bundle: true, format: "esm", write: false,
      platform: "neutral", logLevel: "silent",
      // STUBBED THROUGH A PLUGIN, NOT MARKED EXTERNAL AND STRIPPED AFTER.
      //
      // `external` leaves the import in the output and the first cut of this
      // guard deleted those lines with /^import .*$/gm - which does not match
      // an import spread over four lines, so the module came out as a stray
      // `} from "./transferPaper";` and would not parse. Resolving them to a
      // stub means there is nothing to strip.
      //
      // Both reach the browser or the session. Only `documentsFor` and
      // `noteFilePath` are exercised and neither calls them.
      plugins: [STUB],
    });
  } finally {
    if (planted) await rm(planted, { force: true });
  }
  await writeFile(out, result.outputFiles[0].text, "utf8");
  const mod = await import(pathToFileURL(out).href);
  return { mod, clean: () => rm(dir, { recursive: true, force: true }) };
}

const LINES = [{ id: 1, product: "Panado 500mg", sent: 10, counted: null }];

function paperFaults(mod) {
  const found = [];
  const despatched = mod.documentsFor({
    status: "despatched", counted_at: null, lines: LINES });
  const counted = mod.documentsFor({
    status: "counted", counted_at: "2026-11-23T10:00:00", lines: LINES });
  const requested = mod.documentsFor({
    status: "requested", counted_at: null, lines: LINES });

  // A RECEIPT BEFORE ANYBODY COUNTED SAYS SOMETHING FALSE. It prints sent and
  // counted side by side and summarises how many lines agree; asked for
  // before the count, every line reads as a disagreement with nothing - a
  // document accusing the branch that simply has not opened the boxes yet.
  if (despatched.received) {
    found.push("a receipt note is offered on a transfer nobody has counted. "
      + "It prints sent against counted and summarises what agrees, so "
      + "before the count it accuses the receiving branch of a shortfall it "
      + "has not had the chance to deny");
  }
  if (!counted.received) {
    found.push("a counted transfer cannot produce its receipt, which is the "
      + "document the receiving branch signs and keeps");
  }
  // AND THE NOTE IS AVAILABLE EARLY, which is when a branch wants the list.
  if (!requested.sent) {
    found.push("a note waiting to be agreed cannot be printed. That is "
      + "exactly when a branch wants the list in front of somebody");
  }
  if (!despatched.sent) {
    found.push("a despatched transfer cannot produce its own note - the "
      + "paper that travels in the van");
  }

  // THE MISSING PRICE MOVED WITH THE RENDERER. It used to be checked here,
  // on `toPaperNote`, because the browser built the document; the server
  // builds it now and the rule is asserted against the real PDF bytes in
  // `qa/a-transfer-note-is-a-file-somebody-can-send.py`, which reads the
  // document back and looks for "no price recorded" rather than 0.00.
  return found;
}

async function report() {
  const [feed, nav, docs, count] = await Promise.all(
    [FEED, NAV, DOCS, COUNT].map(read));
  const { mod, clean } = await loadDocs();
  try {
    const found = [...pageFaults(feed, nav, docs, count),
                   ...paperFaults(mod)];
    if (!found.length) {
      console.log("ok  a transfer can be started from the page that lists "
        + "them, by anybody holding either capability, and both shops can "
        + "take both documents");
      return 0;
    }
    for (const said of found) console.log(`FAIL  ${said}`);
    return 1;
  } finally {
    await clean();
  }
}

const SOURCE_PLANTS = [
  {
    says: "the start action is left in the source but shown to nobody",
    file: "feed",
    from: "primary={(maySend || mayAsk) ? (",
    to: "primary={false ? (",
    catches: (f) => f.some((s) => /shown to nobody/.test(s)),
  },
  {
    says: "the start action is removed from the page head altogether",
    file: "feed",
    from: "        primary={(maySend || mayAsk) ? (",
    to: "        xprimary={(maySend || mayAsk) ? (",
    catches: (f) => f.some((s) => /no primary action/.test(s)),
  },
  {
    says: "the start action is offered only to whoever may send",
    file: "feed",
    from: "primary={(maySend || mayAsk) ? (",
    to: "primary={maySend ? (",
    catches: (f) => f.some((s) => /only to whoever may SEND/.test(s)),
  },
  {
    says: "the sidebar stops admitting the request capability",
    file: "nav",
    from: '        needs: ["stock.count_in", "stock.transfer",\n'
      + '                "stock.request_transfer"] },',
    to: '        needs: "stock.count_in" },',
    catches: (f) => f.some((s) => /does not admit/.test(s)),
  },
  {
    says: "the receipt button is gated on the direction tab",
    file: "feed",
    from: "{documentsFor(note).received && (",
    to: '{documentsFor(note).received && way === "in" && (',
    catches: (f) => f.some((s) => /gated on the direction tab/.test(s)),
  },
];

const PURE_PLANTS = [
  {
    says: "a receipt is offered before anybody has counted",
    from: "received: Boolean(note.counted_at),",
    to: "received: true,",
    catches: (f) => f.some((s) => /nobody has counted/.test(s)),
  },
  {
    says: "a missing price is mapped to a nought",
    from: 'cost: typeof l.cost === "number" ? l.cost : undefined,',
    to: "cost: l.cost ?? 0,",
    catches: (f) => f.some((s) => /reads as free/.test(s)),
  },
];

async function plant() {
  let worst = 0;
  const base = {
    feed: await read(FEED), nav: await read(NAV), docs: await read(DOCS),
  };
  const { mod, clean } = await loadDocs();
  try {
    for (const p of SOURCE_PLANTS) {
      if (!base[p.file].includes(p.from)) {
        console.log(`FAIL  ${p.says}: could not be planted. The source has `
          + `moved and this plant no longer tests anything`);
        worst = 1;
        continue;
      }
      const world = { ...base };
      world[p.file] = base[p.file].replace(p.from, p.to);
      const found = pageFaults(world.feed, world.nav, world.docs);
      if (p.catches(found)) {
        console.log(`ok  planted fault caught - ${p.says}`);
      } else {
        console.log(`FAIL  planted "${p.says}" and the guard did not notice`);
        worst = 1;
      }
    }
  } finally {
    await clean();
  }

  for (const p of PURE_PLANTS) {
    let loaded;
    try {
      loaded = await loadDocs(p);
    } catch (e) {
      console.log(`FAIL  ${p.says}: could not be planted (${e.message})`);
      worst = 1;
      continue;
    }
    try {
      if (p.catches(paperFaults(loaded.mod))) {
        console.log(`ok  planted fault caught - ${p.says}`);
      } else {
        console.log(`FAIL  planted "${p.says}" and the guard did not notice`);
        worst = 1;
      }
    } finally {
      await loaded.clean();
    }
  }
  return worst;
}

process.exit(await (process.argv.includes("--plant") ? plant() : report()));
