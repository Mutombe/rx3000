import fs from "node:fs";
const BOOK = JSON.parse(fs.readFileSync(
  "C:/Users/PC/AppData/Local/Temp/claude/f75bc92afcbc0b3b/6d5bc22f-b856-4dc0-91e1-75f436accb9d/scratchpad/book.json", "utf8"));

export default async function run(page) {
  // The book, served to the component's own fetch.
  await page.route("**/dosage-abbreviations*", (r) => r.fulfill({
    status: 200, contentType: "application/json",
    body: JSON.stringify({ groups: { all: Object.entries(BOOK).map(
      ([code, expansion]) => ({ code, expansion, says: expansion,
                                group: "all", latin: "" })) } }),
  }));
  await page.reload();
  await page.waitForTimeout(900);

  const box = page.locator("#sig");
  const out = async () => (await page.locator("#out").getAttribute("data-value")) ?? "";
  const results = [];

  async function type(label, keys) {
    await box.fill("");
    await page.waitForTimeout(120);
    await box.focus();
    for (const k of keys) {
      await page.keyboard.press(k === " " ? "Space" : k);
      await page.waitForTimeout(55);
    }
    results.push({ label, got: await out() });
  }

  // 1. a prefix with the dropdown open, then space = take the highlighted one
  await type("td + space  (tds highlighted)", [..."td", " "]);
  // 2. the thing they asked for: F then several spaces then a word
  await type("F + 4 spaces + APPLY", ["F", " ", " ", " ", " ", ..."APPLY"]);
  // 3. free text, then a space after it
  await type("SPRAY ACROSS THE SPINE", [..."SPRAY ACROSS THE SPINE", " "]);
  // 4. a plain word nobody has heard of, then space, then more
  await type("WIBBLE + space + WOBBLE", [..."WIBBLE", " ", ..."WOBBLE"]);
  // 5. two spaces mid-sentence
  await type("1T  TDS (two spaces)", [..."1T", " ", " ", ..."TDS"]);
  // 6. and what blur does to it
  await box.fill("");
  await box.focus();
  for (const k of ["F", " ", " ", " ", " ", ..."APPLY"]) {
    await page.keyboard.press(k === " " ? "Space" : k);
    await page.waitForTimeout(55);
  }
  const beforeBlur = await out();
  await page.locator("#out").click();
  await page.waitForTimeout(400);
  results.push({ label: "...then blur", got: `${beforeBlur}  ->  ${await out()}` });

  return results;
}
