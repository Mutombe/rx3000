/**
 * Read a source file with its line endings normalised.
 *
 * WHY THIS IS NOT A DETAIL
 *
 * This checkout is on Windows with git's autocrlf, so files are CRLF on disk
 * and LF in the repository. A guard that matches on "\n" against CRLF finds
 * nothing and says so in the language of success: the planted fault in
 * one-box-is-one-scan.mjs reported "the rule has moved" when the rule was
 * exactly where it should be, and the drift check between two identical files
 * would have called them different at line 1.
 *
 * A guard that cannot run on the machine it is run on is worse than no guard,
 * because it is counted as green. So every guard that reads source reads it
 * through here.
 */
import { readFileSync as readRaw } from "node:fs";

export function readSource(path) {
  return readRaw(path, "utf8").replace(/\r\n/g, "\n");
}
