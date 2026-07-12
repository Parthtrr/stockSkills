import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const membershipLists = {
  "NIFTY Midcap 150": [
    "ABCAPITAL", "AIAENG", "AJANTPHARM", "APARINDS", "AUBANK", "AUROPHARMA", "BANDHANBNK", "BHARATFORG", "BHEL", "BSE", "CUMMINSIND", "FEDERALBNK", "GLAND", "GMRAIRPORT", "GVT&D", "IDEA", "IPCALAB", "KEI", "LLOYDSME", "LUPIN", "MAHABANK", "NAM-INDIA", "NLCINDIA", "NMDC", "NYKAA", "OFSS", "PHOENIXLTD", "POLYCAB", "POWERINDIA", "SAIL", "SOLARINDS", "SONACOMS", "STARHEALTH", "THERMAX",
  ],
  "NIFTY Smallcap 250": [
    "ELGIEQUIP", "ALIVUS", "GESHIP", "CCL", "FINCABLES", "SHYAMMETL", "METROPOLIS", "PNBHOUSING", "KARURVYSYA", "SCI", "AARTIIND", "MANAPPURAM", "BALRAMCHIN", "ENGINERSIN", "SCHNEIDER", "TRIVENI", "DELHIVERY", "CARBORUNIV", "VTL", "RRKABEL", "ANANDRATHI", "INOXINDIA", "TRITURBINE", "MCX", "EMCURE", "NAVINFLUOR", "SAILIFE", "HONASA", "HSCL", "VIJAYA", "LAURUSLABS", "ANGELONE", "KIRLOSENG", "CRAFTSMAN", "GRANULES", "CHENNPETRO", "ACMESOLAR", "NETWEB", "SYRMA", "ASTERDM", "J&KBANK", "RBLBANK", "DATAPATTNS", "HFCL", "ABSLAMC", "AKUMS", "WELCORP", "JINDALSAW", "IFCI", "JBCHEPHARM", "ZENTEC", "WELSPUNLIV",
  ],
  "NIFTY Pharma": ["AJANTPHARM", "AUROPHARMA", "GLAND", "GRANULES", "IPCALAB", "JBCHEPHARM", "LAURUSLABS", "LUPIN", "TORNTPHARM", "ZYDUSLIFE"],
  "NIFTY Healthcare": ["APOLLOHOSP", "AUROPHARMA", "GRANULES", "IPCALAB", "LAURUSLABS", "LUPIN", "METROPOLIS", "TORNTPHARM", "ZYDUSLIFE"],
  "NIFTY Realty": ["PHOENIXLTD"],
  "NIFTY Chemicals": ["AARTIIND", "HSCL", "NAVINFLUOR", "SOLARINDS"],
  "NIFTY India Defence": ["ASTRAMICRO", "DATAPATTNS", "DYNAMATECH", "MIDHANI", "MTARTECH", "PARAS", "SOLARINDS", "ZENTEC"],
  "NIFTY Energy": ["ABB", "ADANIENSOL", "ADANIGREEN", "ADANIPOWER", "BHEL", "CGPOWER", "GVT&D", "NLCINDIA", "POWERINDIA", "THERMAX", "TRITURBINE"],
};

const indexAliases = new Map([
  ["nifty midcap 150", "NIFTY Midcap 150"],
  ["nifty smallcap 250", "NIFTY Smallcap 250"],
  ["nifty pharma", "NIFTY Pharma"],
  ["nifty healthcare", "NIFTY Healthcare"],
  ["nifty health care", "NIFTY Healthcare"],
  ["nifty realty", "NIFTY Realty"],
  ["nifty chemicals", "NIFTY Chemicals"],
  ["nifty chemical", "NIFTY Chemicals"],
  ["nifty india defence", "NIFTY India Defence"],
  ["nifty defence", "NIFTY India Defence"],
  ["nifty energy", "NIFTY Energy"],
]);

const commandArguments = process.argv.slice(2);
let inputArgument;
let indicesArgument;
let outputArgument;

for (let position = 0; position < commandArguments.length; position += 1) {
  const argument = commandArguments[position];
  if (argument === "--indices") {
    indicesArgument = commandArguments[position + 1];
    position += 1;
  } else if (argument === "--output") {
    outputArgument = commandArguments[position + 1];
    position += 1;
  } else if (argument.startsWith("--")) {
    console.error(`Unknown option: ${argument}`);
    process.exit(64);
  } else if (!inputArgument) {
    inputArgument = argument;
  } else {
    console.error(`Unexpected argument: ${argument}`);
    process.exit(64);
  }
}

if (!inputArgument) {
  console.error("Input .xlsx path is required. Please provide the input .xlsx path.");
  process.exit(64);
}
if (!indicesArgument?.trim()) {
  console.error("Index list is required. Please provide the index list to include.");
  process.exit(64);
}

const requestedIndexNames = indicesArgument
  .split(",")
  .map((indexName) => indexName.trim())
  .filter(Boolean)
  .map((indexName) => indexAliases.get(indexName.toLowerCase()));
const invalidIndexNames = indicesArgument
  .split(",")
  .map((indexName) => indexName.trim())
  .filter((indexName) => indexName && !indexAliases.has(indexName.toLowerCase()));
if (invalidIndexNames.length) {
  console.error(`Unsupported index name(s): ${invalidIndexNames.join(", ")}.`);
  process.exit(64);
}
if (!requestedIndexNames.length) {
  console.error("Index list is required. Please provide the index list to include.");
  process.exit(64);
}

const selectedIndexNames = [...new Set(requestedIndexNames)];
const selectedIndexSet = new Set(selectedIndexNames);
const inputPath = path.resolve(inputArgument);
if (path.extname(inputPath).toLowerCase() !== ".xlsx") {
  console.error(`Input must be an .xlsx file: ${inputPath}`);
  process.exit(64);
}

try {
  await fs.access(inputPath);
} catch {
  console.error(`Input workbook was not found: ${inputPath}`);
  process.exit(66);
}

const defaultOutputName = `${path.basename(inputPath, ".xlsx")}_index_constituent_stocks.xlsx`;
const outputPath = outputArgument
  ? path.resolve(outputArgument)
  : path.join(path.dirname(inputPath), defaultOutputName);

const subSectorByTicker = {
  AARTIIND: "Specialty Chemicals", ABB: "Electrification & Automation", ABCAPITAL: "Diversified Financial Services", ABSLAMC: "Asset Management", ACMESOLAR: "Renewable Power", ADANIENSOL: "Power Transmission & Distribution", ADANIGREEN: "Renewable Power", ADANIPOWER: "Thermal Power Generation", AIAENG: "Industrial Castings", AJANTPHARM: "Branded Generics", AKUMS: "Contract Development & Manufacturing (CDMO)", ALIVUS: "Active Pharmaceutical Ingredients (APIs)", ANANDRATHI: "Wealth Management & Broking", ANGELONE: "Retail Broking & WealthTech", APARINDS: "Conductors, Cables & Specialty Oils", APOLLOHOSP: "Hospitals", ASTERDM: "Hospitals", ASTRAMICRO: "Defence Electronics & Satcom", AUBANK: "Retail Banking", AUROPHARMA: "APIs & Generic Formulations", BALRAMCHIN: "Sugar & Ethanol", BANDHANBNK: "Retail & Microfinance Banking", BHARATFORG: "Industrial & Auto Forgings", BHEL: "Power Equipment", BSE: "Stock Exchange", CARBORUNIV: "Abrasives & Industrial Ceramics", CCL: "Instant Coffee", CGPOWER: "Power Equipment & Industrial Systems", CHENNPETRO: "Refining & Marketing", CRAFTSMAN: "Precision Engineering & Auto Components", CUMMINSIND: "Engines & Power Solutions", DATAPATTNS: "Defence Electronics", DELHIVERY: "Integrated Logistics", DYNAMATECH: "Aerospace Structures & Precision Engineering", ELGIEQUIP: "Air Compressors", EMCURE: "Branded Formulations", ENGINERSIN: "Engineering Consultancy & EPC", FEDERALBNK: "Private Banking", FINCABLES: "Wires & Cables", GESHIP: "Crude Tanker Shipping", GLAND: "Injectable CDMO", GMRAIRPORT: "Airports", GRANULES: "APIs & Finished Dosages", "GVT&D": "Power Transmission & Distribution Equipment", HFCL: "Telecom Equipment & Optical Fibre", HONASA: "Beauty & Personal Care", HSCL: "Specialty Chemicals & Battery Materials", IDEA: "Wireless Telecom", IFCI: "Development Finance", INOXINDIA: "Cryogenic & Industrial Gas Equipment", IPCALAB: "APIs & Branded Formulations", "J&KBANK": "Regional Banking", JBCHEPHARM: "Branded Formulations", JINDALSAW: "Steel Pipes & Tubes", KARURVYSYA: "Commercial & Retail Banking", KEI: "Wires & Cables", KIRLOSENG: "Industrial Engines", LAURUSLABS: "APIs & CDMO", LLOYDSME: "Iron Ore & Steel", LUPIN: "Branded Generics", MAHABANK: "Public Sector Banking", MANAPPURAM: "Gold Loans & NBFC", MCX: "Commodity Exchange", METROPOLIS: "Pathology & Diagnostics", MIDHANI: "Specialty Alloys", MTARTECH: "Precision Engineering for Defence & Clean Energy", "NAM-INDIA": "Asset Management", NAVINFLUOR: "Fluorochemicals", NLCINDIA: "Lignite Mining & Power", NETWEB: "High Performance Computing", NMDC: "Iron Ore Mining", NYKAA: "Beauty & Personal Care Retail", OFSS: "Banking & Financial Software", PARAS: "Defence Optics & Electronics", PHOENIXLTD: "Retail-Led Commercial Real Estate", PNBHOUSING: "Housing Finance", POLYCAB: "Wires & Cables", POWERINDIA: "Power Transmission & Distribution Equipment", RBLBANK: "Private Banking", RRKABEL: "Wires & Cables", SAIL: "Integrated Steel", SAILIFE: "Contract Research, Development & Manufacturing (CRDMO)", SCHNEIDER: "Energy Management & Automation", SCI: "Shipping", SHYAMMETL: "Integrated Steel & Ferro Alloys", SOLARINDS: "Industrial & Defence Explosives", SONACOMS: "EV Driveline & Auto Components", STARHEALTH: "Health Insurance", SYRMA: "Electronics Manufacturing Services", THERMAX: "Industrial Energy & Environmental Solutions", TORNTPHARM: "Branded Formulations", TRITURBINE: "Industrial Steam Turbines", TRIVENI: "Sugar, Ethanol & Engineering", VIJAYA: "Pathology & Diagnostics", VTL: "Textiles (Yarn & Fabric)", WELCORP: "Steel Pipes", WELSPUNLIV: "Home Textiles", ZENTEC: "Defence Simulation & Anti-Drone Systems", ZYDUSLIFE: "Formulations & APIs",
};

const wideMarketIndices = new Set(["NIFTY Midcap 150", "NIFTY Smallcap 250"]);
const requiredColumns = ["Ticker", "Industry"];
const input = await FileBlob.load(inputPath);
const sourceWorkbook = await SpreadsheetFile.importXlsx(input);

let matchedRows;
let missedRows;
try {
  matchedRows = sourceWorkbook.worksheets.getItem("matched").getUsedRange().values;
  missedRows = sourceWorkbook.worksheets.getItem("missed").getUsedRange().values;
} catch {
  throw new Error("Input workbook must contain sheets named 'matched' and 'missed'.");
}

const sourceHeaders = matchedRows[0];
const missingColumns = requiredColumns.filter((header) => !sourceHeaders.includes(header));
if (missingColumns.length) throw new Error(`Input workbook is missing required column(s): ${missingColumns.join(", ")}`);

const tickerIndex = sourceHeaders.indexOf("Ticker");
const industryIndex = sourceHeaders.indexOf("Industry");
const sourceColumnIndexes = sourceHeaders
  .map((header, index) => ({ header, index }))
  .filter(({ header }) => header !== "Ticker" && header !== "Net_Score");
const industryColumnPosition = sourceColumnIndexes.findIndex(({ header }) => header === "Industry");
const sourceColumnsBeforeSubSector = sourceColumnIndexes.slice(0, industryColumnPosition + 1);
const sourceColumnsAfterSubSector = sourceColumnIndexes.slice(industryColumnPosition + 1);

function membershipsFor(ticker) {
  return Object.entries(membershipLists)
    .filter(([, tickers]) => tickers.includes(ticker))
    .map(([indexName]) => indexName);
}

const seenTickers = new Set();
const outputRows = [...matchedRows.slice(1), ...missedRows.slice(1)]
  .map((row) => {
    const ticker = row[tickerIndex];
    const memberships = membershipsFor(ticker).filter((indexName) => selectedIndexSet.has(indexName));
    if (!memberships.length || seenTickers.has(ticker)) return null;
    seenTickers.add(ticker);
    const subSector = subSectorByTicker[ticker];
    if (!subSector) throw new Error(`Missing sub-sector classification for ${ticker}`);
    const industry = String(row[industryIndex] ?? "").trim();
    return [
      ticker,
      memberships.filter((indexName) => wideMarketIndices.has(indexName)).join(" | "),
      memberships.filter((indexName) => !wideMarketIndices.has(indexName)).join(" | "),
      ...sourceColumnsBeforeSubSector.map(({ index }) => row[index]),
      industry.toLowerCase() === subSector.toLowerCase() ? null : subSector,
      ...sourceColumnsAfterSubSector.map(({ index }) => row[index]),
    ];
  })
  .filter(Boolean)
  .sort((left, right) => String(left[0]).localeCompare(String(right[0])));

const headers = [
  "Ticker", "Wide Market Index", "Sectoral Index",
  ...sourceColumnsBeforeSubSector.map(({ header }) => header),
  "Sub Sector",
  ...sourceColumnsAfterSubSector.map(({ header }) => header),
];
const workbook = Workbook.create();
const sheet = workbook.worksheets.add("Index_Constituents");
const lastRow = outputRows.length + 1;

sheet.getRange("A1:T1").values = [headers];
sheet.getRange(`A2:T${lastRow}`).values = outputRows;
sheet.getRange(`A1:T${lastRow}`).format.font = { name: "Aptos", size: 10, color: "#111827" };
sheet.getRange("A1:T1").format = {
  fill: "#E5E7EB",
  font: { name: "Aptos", size: 10, bold: true, color: "#111827" },
  horizontalAlignment: "center",
  verticalAlignment: "center",
  borders: { preset: "all", style: "thin", color: "#9CA3AF" },
};
sheet.getRange(`A2:T${lastRow}`).format = {
  verticalAlignment: "center",
  borders: { preset: "all", style: "thin", color: "#E5E7EB" },
};
sheet.getRange(`B2:C${lastRow}`).format.wrapText = true;
sheet.getRange(`G2:I${lastRow}`).format.wrapText = true;
sheet.getRange("A:A").format.columnWidth = 16;
sheet.getRange("B:B").format.columnWidth = 28;
sheet.getRange("C:C").format.columnWidth = 42;
sheet.getRange("D:F").format.columnWidth = 14;
sheet.getRange("G:G").format.columnWidth = 26;
sheet.getRange("H:H").format.columnWidth = 32;
sheet.getRange("I:I").format.columnWidth = 36;
sheet.getRange("J:K").format.columnWidth = 10;
sheet.getRange("L:L").format.columnWidth = 26;
sheet.getRange("M:R").format.columnWidth = 14;
sheet.getRange("S:T").format.columnWidth = 15;
sheet.getRange(`D2:F${lastRow}`).format.numberFormat = "#,##0.00;[Red](#,##0.00);-";
sheet.getRange(`J2:K${lastRow}`).format.numberFormat = "0.0;[Red](0.0);-";
sheet.getRange(`M2:R${lastRow}`).format.numberFormat = "0.00;[Red](0.00);-";
sheet.getRange(`S2:T${lastRow}`).format.numberFormat = "#,##0.0;[Red](#,##0.0);-";
sheet.getRange("A1:T1").format.rowHeight = 32;
sheet.getRange(`A2:T${lastRow}`).format.rowHeight = 26;
sheet.showGridLines = false;
sheet.freezePanes.freezeRows(1);
sheet.freezePanes.freezeColumns(1);

const errorCheck = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "formula error scan",
});
if (!errorCheck.ndjson.includes("matched 0")) throw new Error("Generated workbook contains a formula error.");

await fs.mkdir(path.dirname(outputPath), { recursive: true });
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);
console.log(JSON.stringify({ outputPath, rows: outputRows.length, selectedIndices: selectedIndexNames, directMembershipOnly: true }));
