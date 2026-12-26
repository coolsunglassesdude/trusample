import type { Table } from "./table";

/**
 * SAMPLE DATA. Every value is generated from a fixed seed and is not a measurement. The flaws are
 * deliberate, and sample-findings.ts describes the same flaws.
 */

/** Small repeatable generator, so the sample tables never change between visits. */
function createRandom(seed: number) {
  let state = seed;
  return () => {
    state = (state * 1_664_525 + 1_013_904_223) % 4_294_967_296;
    return state / 4_294_967_296;
  };
}

function around(random: () => number, center: number, spread: number, digits: number): string {
  return (center + (random() - 0.5) * 2 * spread).toFixed(digits);
}

const pad = (value: number) => String(value).padStart(2, "0");
const NITROGEN_RATES = [0, 60, 120, 180, 240];

function grainYield(version: number): Table {
  const random = createRandom(11);
  const rows: Table["rows"] = [];
  for (let block = 1; block <= 4; block += 1) {
    for (const rate of NITROGEN_RATES) {
      const plot = String(rows.length + 1);
      const mean = 4.2 + 4.1 * (1 - Math.exp(-rate / 95));
      const harvested = block === 4 ? "2026-08-06" : "2026-08-04";
      const measured = around(random, mean, 0.45, 2);
      const moisture = around(random, 14.2, 0.9, 1);
      rows.push([plot, String(block), String(rate), measured, moisture, harvested]);
    }
  }
  rows[6][3] = null;
  rows[15][4] = "31.5";
  if (version === 1) {
    rows[12][3] = null;
    rows[3][3] = "7,12";
    rows.splice(11, 0, [...rows[10]]);
  }
  return {
    columns: [
      "plot",
      "block",
      "nitrogen_rate_kg_ha",
      "grain_yield_t_ha",
      "grain_moisture_pct",
      "harvest_date",
    ],
    rows,
  };
}

function soilNitrate(): Table {
  const random = createRandom(23);
  const rows: Table["rows"] = [];
  for (let plot = 1; plot <= 20; plot += 1) {
    for (const depth of [30, 60]) {
      const rate = NITROGEN_RATES[(plot - 1) % 5];
      const nitrate = around(random, (depth === 30 ? 9 : 5) + rate / 22, 1.8, 1);
      const id = `C${pad(rows.length + 1)}`;
      rows.push([id, String(plot), String(depth), nitrate, "2026-08-12"]);
    }
  }
  for (const index of [8, 21, 34]) rows[index][3] = null;
  rows[26][3] = "96.4";
  rows[31][4] = "12/08/2026";
  return { columns: ["core", "plot", "depth_cm", "nitrate_n_mg_kg", "sampled_on"], rows };
}

function potBiomass(): Table {
  const random = createRandom(37);
  const rows: Table["rows"] = [];
  for (const rate of NITROGEN_RATES) {
    for (let replicate = 1; replicate <= 6; replicate += 1) {
      const pot = rows.length + 1;
      const shoot = around(random, 11 + rate / 26, 1.4, 1);
      const root = around(random, 5.5 + rate / 90, 0.7, 1);
      rows.push([`P${pad(pot)}`, String(rate), shoot, root, pot > 25 ? "44" : "42"]);
    }
  }
  rows[9][3] = null;
  rows[17][2] = "41.8";
  return {
    columns: [
      "pot",
      "nitrogen_rate_kg_ha",
      "shoot_dry_mass_g",
      "root_dry_mass_g",
      "days_after_sowing",
    ],
    rows,
  };
}

function larvalTracking(): Table {
  const random = createRandom(41);
  const rows: Table["rows"] = [];
  for (let larva = 1; larva <= 48; larva += 1) {
    for (let minute = 1; minute <= 20; minute += 1) {
      if (larva === 17 && minute > 17) continue;
      const phase = Math.floor((minute - 1) / 5) % 2 === 0 ? "light" : "dark";
      const distance = around(random, phase === "light" ? 62 : 118, 24, 1);
      rows.push([`L${pad(larva)}`, larva <= 24 ? "A" : "B", String(minute), phase, distance]);
    }
  }
  for (const index of [102, 103, 480, 611, 790]) rows[index][4] = null;
  rows[255][4] = "-4.2";
  rows[700][4] = "412.6";
  return { columns: ["larva_id", "clutch", "minute", "phase", "distance_moved_mm"], rows };
}

function doseResponse(): Table {
  const random = createRandom(53);
  const rows: Table["rows"] = [];
  [0, 5, 10, 25, 50, 100, 200].forEach((dose, column) => {
    ["A", "B", "C", "D"].forEach((letter) => {
      const mean = 74 + 40 * Math.sin(Math.min(dose, 120) / 60) - dose / 6;
      rows.push([`${letter}${column + 1}`, String(dose), around(random, mean, 9, 1), "8"]);
    });
  });
  rows[13][2] = null;
  rows.push([...rows[5]]);
  return {
    columns: ["well", "caffeine_concentration_mg_l", "mean_distance_mm", "larvae"],
    rows,
  };
}

function transectSamples(): Table {
  const random = createRandom(67);
  const rows: Table["rows"] = [];
  for (let month = 3; month <= 8; month += 1) {
    for (let station = 1; station <= 12; station += 1) {
      if (month === 6 && station === 9) continue;
      for (const depth of ["surface", "bottom"]) {
        const salinity = around(random, 31 - station * 2.1 + (depth === "bottom" ? 2 : 0), 1.2, 1);
        const turbidity = around(random, 6 + station * 0.9, 2.4, 1);
        const oxygen = around(random, depth === "bottom" ? 6.8 : 8.1, 0.6, 2);
        rows.push([`S${pad(station)}`, `2026-${pad(month)}`, depth, salinity, turbidity, oxygen]);
      }
    }
  }
  for (const index of [19, 47, 90, 121]) rows[index][4] = null;
  rows[63][2] = "Bottom";
  rows[104][4] = "148.0";
  return {
    columns: [
      "station",
      "survey_month",
      "depth",
      "salinity_psu",
      "turbidity_ntu",
      "dissolved_oxygen_mg_l",
    ],
    rows,
  };
}

function filmEfficiency(version: number): Table {
  const random = createRandom(79);
  const rows: Table["rows"] = [];
  const readings = version === 1 ? 25 : 50;
  [25, 50, 85].forEach((humidity) => {
    for (let film = 1; film <= 4; film += 1) {
      for (let reading = 0; reading < readings; reading += 1) {
        const hour = reading * 4;
        const mean = 19.4 * Math.exp((-hour * humidity) / 42_000);
        rows.push([`H${humidity}-${film}`, String(humidity), String(hour), around(random, mean, 0.25, 2)]);
      }
    }
  });
  if (version === 1) {
    for (const index of [14, 15, 16, 88, 171, 240]) rows[index][3] = null;
    rows[132][3] = "118.20";
    rows.push([...rows[299]]);
  } else {
    for (const index of [73, 402]) rows[index][3] = null;
    rows[350][3] = "4.10";
  }
  return { columns: ["film_id", "relative_humidity_pct", "hour", "efficiency_pct"], rows };
}

function encapsulationReadings(): Table {
  const random = createRandom(97);
  const rows: Table["rows"] = [];
  const loss = { "glass-glass": 0.03, polymer: 0.09, none: 0.31 };
  Object.entries(loss).forEach(([type, rate]) => {
    for (let film = 1; film <= 5; film += 1) {
      for (const day of [0, 7, 14, 21, 28, 35]) {
        rows.push([`${type[0].toUpperCase()}${film}`, type, String(day), around(random, 19 - day * rate, 0.3, 2)]);
      }
    }
  });
  rows[44][3] = null;
  return { columns: ["film_id", "encapsulation", "day", "efficiency_pct"], rows };
}

const sampleTables: Record<string, () => Table> = {
  "ds-wheat-yield@1": () => grainYield(1),
  "ds-wheat-yield@2": () => grainYield(2),
  "ds-wheat-soil@1": soilNitrate,
  "ds-wheat-pot@1": potBiomass,
  "ds-zebrafish-track@1": larvalTracking,
  "ds-zebrafish-dose@1": doseResponse,
  "ds-estuary-water@1": transectSamples,
  "ds-perovskite-log@1": () => filmEfficiency(1),
  "ds-perovskite-log@2": () => filmEfficiency(2),
  "ds-perovskite-encapsulation@1": encapsulationReadings,
};

export function versionKey(datasetId: string, version: number): string {
  return `${datasetId}@${version}`;
}

export function createSampleTable(datasetId: string, version: number): Table | null {
  return sampleTables[versionKey(datasetId, version)]?.() ?? null;
}
