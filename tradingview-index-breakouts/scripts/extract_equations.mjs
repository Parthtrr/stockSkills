import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";
import { pathToFileURL } from "node:url";

const normalizeHeader = (value) =>
  String(value ?? "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "");

const normalizeSheetName = (value) => String(value ?? "").trim().toLowerCase();

export async function extractTradingViewEquations(inputPath) {
  if (!inputPath || !/\.xlsx$/i.test(inputPath)) {
    throw new Error("Provide one .xlsx workbook path.");
  }

  const input = await FileBlob.load(inputPath);
  const workbook = await SpreadsheetFile.importXlsx(input);
  const targetName = "tradingview_ew_indices";
  const sheet = workbook.worksheets.items.find(
    (candidate) => normalizeSheetName(candidate.name) === targetName,
  );

  if (!sheet) {
    const availableSheets = workbook.worksheets.items.map((candidate) => candidate.name);
    throw new Error(
      `No TradingView_EW_Indices sheet found. Available sheets: ${availableSheets.join(", ")}`,
    );
  }

  const usedRange = sheet.getUsedRange();
  const values = usedRange.values;
  const headerRowIndex = values.findIndex((row) => {
    const headers = row.map(normalizeHeader);
    return (
      headers.includes("index") &&
      (headers.includes("tradingviewequation") || headers.includes("equation"))
    );
  });

  if (headerRowIndex < 0) {
    throw new Error(
      `No row containing Index and either TradingView Equation or Equation headers found in ${sheet.name}.`,
    );
  }

  const headers = values[headerRowIndex].map(normalizeHeader);
  const column = (header) => headers.indexOf(normalizeHeader(header));
  const indexColumn = column("Index");
  const equationColumn =
    column("TradingView Equation") >= 0 ? column("TradingView Equation") : column("Equation");
  const statusColumn = column("TradingView Test Status");
  const constituentsColumn = column("Constituents (NSE)");

  const rows = values
    .slice(headerRowIndex + 1)
    .map((row, offset) => {
      const equation = String(row[equationColumn] ?? "").trim();
      const status = statusColumn >= 0 ? String(row[statusColumn] ?? "").trim() : "";
      return {
        row: headerRowIndex + offset + 2,
        index: String(row[indexColumn] ?? "").trim(),
        equation,
        status,
        constituents:
          constituentsColumn >= 0 ? String(row[constituentsColumn] ?? "").trim() : "",
      };
    })
    .filter(({ index, equation, status }) =>
      index && equation && !/pine\s+script\s+required/i.test(`${equation} ${status}`),
    );

  return {
    workbook: inputPath,
    sheet: sheet.name,
    formulaCount: rows.length,
    formulas: rows,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const result = await extractTradingViewEquations(process.argv[2]);
  console.log(JSON.stringify(result, null, 2));
}
