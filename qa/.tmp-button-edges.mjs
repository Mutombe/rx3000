export default async function run(page) {
  return await page.evaluate(() => {
    const out = {};
    for (const id of ["p", "s", "t", "f"]) {
      const el = document.getElementById(id);
      if (!el) { out[id] = null; continue; }
      const c = getComputedStyle(el);
      out[id] = {
        name: el.textContent.trim(),
        L: c.borderLeftStyle, R: c.borderRightStyle,
        T: c.borderTopStyle, B: c.borderBottomStyle,
      };
    }
    return out;
  });
}