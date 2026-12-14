import { file, input } from "./inputs.js";
export function fields(root, d, change) {
  file(root, "Order export · CSV", d, "orders", change);
  file(root, "Bank ledger · CSV", d, "bank", change);
  input(root, "Expected settlement days", "number", d.settlement_days, (v) => {
    d.settlement_days = v;
    change();
  });
}

export const theme = "stores",
  title = "Daily settlement",
  table = "Batch ledger",
  columns = ["Store / batch", "Result", "Expected", "Deposited", "Variance"],
  start = "Import a settlement",
  intro =
    "Pair the sales report and bank statement for the same period. Enter amounts in Canadian dollars. Replace both sample files together.";
export const meta = {
  icon: "M4 8h20l-4-4m8 20H8l4 4M4 14h12m0 4h12",
  create: "Import CSVs",
  edit: "Edit statements",
  search: "Store or batch",
};
export const match = (row, name) => row.ledger?.[0]?.store === name;
export function metrics(root, j, { el, showMoney }) {
  let totals = Object.values(j.result.stores);
  let sum = (i) => totals.reduce((v, t) => v + t[i], 0);
  for (let [n, k] of ["Expected", "Received", "Absolute variance"].entries()) {
    let part = el(root, "div");
    el(part, "small", k);
    el(part, "strong", showMoney(sum(n), "C$"));
  }
}
export function stage(root, j, { el, button, selectFilter, showMoney }) {
  let data = Object.entries(j.result.stores).sort((a, b) => b[1][2] - a[1][2]);
  let peak = Math.max(1, ...data.flatMap((x) => x[1].slice(0, 2)));
  let line = el(root, "div", "", "line");
  el(line, "h2", "Locations");
  button(line, "All stores", () => selectFilter(""));
  let legend = el(root, "p");
  el(legend, "span", "Expected");
  el(legend, "span", "Received");
  for (let [store, [sales, payout, gap]] of data) {
    let b = button(root, "", () => selectFilter(store), "store");
    let title = el(b, "div", "", "line");
    el(title, "b", store);
    el(title, "span", showMoney(payout, "C$"));
    for (let v of [sales, payout])
      el(b, "i").style.width = Math.max(0, (100 * v) / peak) + "%";
    el(
      b,
      "small",
      gap ? showMoney(gap, "C$") + " absolute variance" : "Balanced",
    );
  }
}
export function cells(tr, r, { el, status, showMoney }) {
  el(
    tr,
    "td",
    r.ledger
      ? r.subject
      : r.subject.replace(/["\[\]]/g, "").replace("orders:", "Order "),
  );
  status(tr, r);
  for (let kind of ["orders", "bank"]) {
    let lines = r.ledger?.filter((l) => l.file === kind);
    el(
      tr,
      "td",
      lines?.length
        ? showMoney(
            lines.reduce((n, l) => n + l.net, 0),
            "",
          )
        : "—",
    );
  }
  el(tr, "td", showMoney(r.variance, ""), r.variance ? "delta" : "");
}
export function detail(root, r, j, { el, showMoney }) {
  el(root, "small", r.finding);
  el(root, "h2", r.subject.replace(/["\[\]]/g, ""));
  if (!r.ledger) el(root, "p", r.evidence);
  else el(root, "strong", showMoney(r.variance, "C$"), "difference");
}
export function inspect(root, r, j, { el, showMoney }) {
  for (let line of r.ledger || []) {
    let block = el(root, "div", "", "record");
    el(block, "small", line.file + " · line " + line.line + " · " + line.date);
    let total = el(block, "div", "", "line");
    el(total, "b", line.order || line.deposit);
    el(total, "strong", showMoney(line.net, "C$"));
    if (line.order)
      el(
        block,
        "p",
        "Gross " +
          line.gross +
          " − refund " +
          line.refund +
          " − fee " +
          line.fee,
      );
  }
}
