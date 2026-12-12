import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import gates from "../docs/builder/lib/gates.js";

const paper = readFileSync(new URL("../docs/examples/capital-bikeshare/paper.md", import.meta.url), "utf8");
const row = "| 两年合并 | 500/231 | −764.6 | +1019.2 | +254.7 |";
const check = (sourceText, draft, task = "6.2") => gates.runDeterministicGate(task, draft, { sourceText });

test("published paper, swapped values, and reversed sign", () => {
  assert.equal(paper.split(row).length, 2);
  for (const [newRow, expectedColumns] of [
    [row, []],
    [row.replace("−764.6 | +1019.2", "+1019.2 | −764.6"), ["临时用户差值", "注册用户差值"]],
    [row.replace("−764.6", "+764.6"), ["临时用户差值"]]
  ]) {
    const draft = paper.replace(row, newRow);
    const result = check(paper, draft);
    assert.equal(result.status, expectedColumns.length ? "BLOCKED" : "PASS");
    assert.deepEqual(result.table_fidelity, { source_tables: 3, matched_tables: 3, source_numeric_cells: 47, compared_cells: 47 });
    const changes = result.findings.filter((f) => f.code === "TABLE_VALUE_CHANGED");
    assert.deepEqual(changes.map((f) => f.column), expectedColumns);
    for (const change of changes) {
      assert.equal(change.row, "两年合并");
      assert.equal(draft.split(/\r?\n/)[change.line - 1], newRow);
    }
  }
});

test("composite labels remain identifiable after reordering and formatting", () => {
  const src = "| year | group | change |\n| --- | --- | --- |\n| 2012 | A\\|B | −8.5 |\n| 2012 | C | +4.2 |";
  const draft = "change | **group** | year\n---: | :--- | ---\n4.2 | C | 2012\n-8.5 | A\\|B | 2012";
  const result = check(src + "\n\n~~~md\n" + src + "\n~~~", draft);
  assert.equal(result.status, "PASS");
  assert.equal(result.table_fidelity.compared_cells, 2);
});

test("partial or ambiguous matches report the actual coverage", () => {
  const src = "| group | n |\n| --- | --- |\n| A | 7 |\n| B | 7 |";
  for (const [draft, compared] of [
    [src.split("\n| B")[0], 1], [src + "\n| B | 7 |", 1], [src.replace("group", "sample"), 0], [src + "\n\n" + src, 0]
  ]) {
    const result = check(src, draft);
    assert.equal(result.status, "WARN");
    assert.equal(result.table_fidelity.compared_cells, compared);
    assert.ok(result.findings.some((f) => f.code === "TABLE_COMPARISON_PARTIAL"));
  }
  const ambiguous = "| group | n | n |\n| --- | --- | --- |\n| A | 7 | 8 |";
  assert.equal(check(ambiguous, ambiguous).status, "WARN");
});

test("comparison applies to same-language revision tasks", () => {
  const src = "| group | delta |\n| --- | --- |\n| A | 4.2 |\n| B | -4.2 |";
  const swapped = src.replace("A | 4.2", "A | -4.2").replace("B | -4.2", "B | 4.2");
  for (const task of ["6.2", "6.3", "6.5"]) assert.equal(check(src, swapped, task).status, "BLOCKED");
  for (const task of ["6.1", "6.4", "6.6", "6.7", "5.3"]) assert.equal(check(src, swapped, task).table_fidelity, undefined);
});
