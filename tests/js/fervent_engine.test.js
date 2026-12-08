// Checks for static/fervent_engine.js (Fervent Lot Cleaner), run with Node by
// tests/test_fervent.py. Cases follow contact-lot-cleaner's own test suite.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..", "..");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root, "static/vendor/libphonenumber-max.js"), "utf8"), ctx);
vm.runInContext(fs.readFileSync(path.join(root, "static/fervent_engine.js"), "utf8"), ctx);
const F = ctx.FerventEngine;
const plain = (x) => JSON.parse(JSON.stringify(x)); // values from the vm context
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test("split name", () => {
  assert.deepEqual(plain(F.splitName("John Doe")), ["John", "Doe"]);
  assert.deepEqual(plain(F.splitName("Jan Gabriel Chavez")), ["Jan", "Gabriel Chavez"]);
  assert.deepEqual(plain(F.splitName("Cher")), ["Cher", ""]);
  assert.deepEqual(plain(F.splitName("   ")), ["", ""]);
});

test("countries and regions", () => {
  assert.equal(F.canonicalCountry("USA"), "United States");
  assert.equal(F.canonicalCountry("u.s.a."), "United States");
  assert.equal(F.canonicalCountry("UK"), "United Kingdom");
  assert.equal(F.canonicalCountry(""), null);
  assert.equal(F.regionForCountry("Philippines"), "SEA");
  assert.equal(F.regionForCountry("Germany"), "DACH");
  assert.equal(F.regionForCountry("Mozambique"), "Africa");
  assert.equal(F.regionForCountry("NonexistentLand"), "");
});

test("excluded titles match whole words only", () => {
  const ex = ["intern", "vice president", "assistant"];
  assert.equal(F.titleExcluded("Marketing Intern", ex), true);
  assert.equal(F.titleExcluded("Executive Assistant", ex), true);
  assert.equal(F.titleExcluded("Senior Vice President, Sales", ex), true);
  assert.equal(F.titleExcluded("International Sales Director", ex), false);
  assert.equal(F.titleExcluded("Head of Internal Audit", ex), false);
  assert.equal(F.titleExcluded("", ex), false);
});

test("phone columns skip non-phone fields", () => {
  const cols = ["Phone", "Phone #", "Account Phone", "Mobile (Valid)", "Contact Number",
    "Number of Employees", "Contact Name", "Contact Title", "Contact ID", "Email"];
  assert.deepEqual(plain(F.detectPhoneCols(cols)),
    ["Phone", "Phone #", "Account Phone", "Mobile (Valid)", "Contact Number"]);
});

test("domestic number without + stays in the row's country", () => {
  assert.deepEqual(plain(F.detectNumber("(646) 207-4500", "US", ["US"])), { number: "16462074500", iso2: "US" });
  assert.deepEqual(plain(F.detectNumber("442079460958", "US", ["GB"])), { number: "442079460958", iso2: "GB" });
  assert.deepEqual(plain(F.detectNumber("+64 6 207 4500", "US", ["US"])), { number: "6462074500", iso2: "NZ" });
});

test("end to end: codes, names, region, phones, deleted log, restore", () => {
  const cols = ["Full Name", "Company", "Country", "Phone", "Mobile", "Job Title", "Notes"];
  const rows = [
    { "Full Name": "Jane Doe", Company: "Acme", Country: "United States", Phone: "(646) 207-4500",
      Mobile: "+44 20 7946 0958", "Job Title": "VP Operations", Notes: "x" },
    { "Full Name": "Bob Lee", Company: "Beta", Country: "United States", Phone: "+1 646 207 4501",
      Mobile: "", "Job Title": "Summer Intern", Notes: "" },
    { "Full Name": "Cara Tan", Company: "Gamma", Country: "Singapore", Phone: "+65 6123 4567",
      Mobile: "", "Job Title": "CFO", Notes: "" },
    { "Full Name": "Dan Roe", Company: "Delta", Country: "United States", Phone: "",
      Mobile: "", "Job Title": "CEO", Notes: "" },
    { "Full Name": "Eve Poe", Company: "Eps", Country: "United States", Phone: "6.39159E+11",
      Mobile: "", "Job Title": "CTO", Notes: "" },
  ];
  const res = F.cleanData(rows, cols, ["United States"], ["intern"]);
  const by = Object.fromEntries(res.rows.map((r) => [r["Full Name"], r]));
  assert.deepEqual(plain(res.columns.slice(0, 7)), ["Upload", "Result Code", "Country", "Region", "Phone", "Phone 2", "Phone3"]);
  assert.equal(res.columns.at(-1), "Notes");

  const jane = by["Jane Doe"];
  assert.equal(jane.Upload, "Yes");
  assert.equal(jane["Result Code"], "New");
  assert.deepEqual([jane["First Name"], jane["Last Name"], jane.Region], ["Jane", "Doe", "NA"]);
  assert.deepEqual([jane.Phone, jane["Phone 2"]], ["16462074500", ""]);

  assert.equal(by["Bob Lee"]["Result Code"], "DNC - Not Target Job Title");
  // Singapore-only number with a US target: kept, tagged, country taken from the number
  assert.equal(by["Cara Tan"]["Result Code"], "Number outside specified country");
  assert.deepEqual([by["Cara Tan"].Phone, by["Cara Tan"].Country, by["Cara Tan"].Region], ["6561234567", "Singapore", "SEA"]);
  assert.equal(by["Dan Roe"]["Result Code"], "No Number");
  assert.equal(by["Eve Poe"]["Result Code"], "No Number");
  assert.equal(res.rows.at(-1)["Result Code"], "No Number"); // No Number rows sort last

  const reasons = plain(res.deletedPhones.map((d) => `${d.name}|${d.number}|${d.reason}`).sort());
  assert.deepEqual(reasons, ["Eve Poe|6.39159E+11|Digits lost in source file", "Jane Doe|442079460958|Outside target country"]);

  // Restore the UK number onto Jane's row: it takes the first empty slot
  const uk = res.deletedPhones.find((d) => d.name === "Jane Doe");
  assert.equal(F.restorePhone(jane, uk), null);
  assert.equal(jane["Phone 2"], "442079460958");
});

test("restore into a full row swaps Phone3 out", () => {
  const row = { __rowIdx: 1, "Full Name": "A B", "Company Name": "C", Phone: "1", "Phone 2": "2", Phone3: "3" };
  const swapped = F.restorePhone(row, { number: "4" });
  assert.equal(row.Phone3, "4");
  assert.deepEqual(plain(swapped), { rowIdx: 1, name: "A B", company: "C", number: "3", reason: "Swapped out by restore" });
});

let failed = 0;
for (const [name, fn] of tests) {
  try { fn(); console.log(`ok - ${name}`); } catch (err) { failed++; console.log(`FAIL - ${name}\n${err.message}`); }
}
console.log(`${tests.length - failed}/${tests.length} passed`);
process.exit(failed ? 1 : 0);
