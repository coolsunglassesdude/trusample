import type { ReportSection } from "@/types";

/**
 * SIMULATED BACKEND. Writes a plain text PDF with the fonts built into every PDF reader, so no
 * library is needed. Those fonts cover Western European characters; others print as "?".
 */
const WIDTH = 595;
const HEIGHT = 842;
const MARGIN = 56;
const LABEL_WIDTH = 130;
const TEXT_WIDTH = WIDTH - 2 * MARGIN;

/** Advance widths of the characters from space to tilde, in thousandths of the font size. */
const DIGITS = Array<number>(10).fill(556);
const REGULAR = [
  278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, ...DIGITS, 278,
  278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
  722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333,
  556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
  278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
];
const BOLD = [
  278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, ...DIGITS, 333,
  333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833,
  722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333,
  556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556,
  333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
];
/** Wide enough for any accented letter, so lines never run past the margin. */
const OTHER_WIDTH = 800;

/** Characters that Windows-1252 keeps outside Latin-1. */
const SPECIAL: Record<string, number> = {
  "€": 0x80, "‚": 0x82, "„": 0x84, "…": 0x85, "Š": 0x8a, "Œ": 0x8c, "Ž": 0x8e, "‘": 0x91,
  "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "–": 0x96, "—": 0x97, "™": 0x99, "š": 0x9a,
  "œ": 0x9c, "ž": 0x9e, "Ÿ": 0x9f,
};

function encode(text: string): string {
  return Array.from(text.normalize("NFC").replace(/\s+/g, " "), (char) => {
    const code = SPECIAL[char] ?? char.codePointAt(0) ?? 0;
    const printable = (code >= 0x20 && code <= 0x7e) || (code >= 0xa0 && code <= 0xff);
    return printable || char in SPECIAL ? String.fromCharCode(code) : "?";
  }).join("");
}

interface Style {
  size: number;
  bold?: boolean;
  color?: string;
}

function measure(text: string, { size, bold }: Style): number {
  const widths = bold ? BOLD : REGULAR;
  let total = 0;
  for (let index = 0; index < text.length; index += 1) {
    total += widths[text.charCodeAt(index) - 32] ?? OTHER_WIDTH;
  }
  return (total * size) / 1000;
}

function wrap(text: string, style: Style, width: number): string[] {
  const lines: string[] = [];
  let line = "";
  for (const word of encode(text).split(" ")) {
    const joined = line ? `${line} ${word}` : word;
    if (measure(joined, style) <= width) {
      line = joined;
      continue;
    }
    if (line) lines.push(line);
    line = "";
    // Only a word wider than the whole line is broken.
    for (const char of word) {
      if (line && measure(line + char, style) > width) {
        lines.push(line);
        line = "";
      }
      line += char;
    }
  }
  lines.push(line);
  return lines;
}

const INK = "0.12 0.16 0.22";
const MUTED = "0.42 0.45 0.5";
const GREEN = "0.09 0.4 0.2";
const BODY: Style = { size: 10 };
const HEADINGS: Record<ReportSection["level"], Style & { space: number }> = {
  1: { size: 14, bold: true, color: GREEN, space: 22 },
  2: { size: 11.5, bold: true, space: 16 },
  3: { size: 10, bold: true, space: 9 },
};

function drawText(text: string, x: number, y: number, { size, bold, color = INK }: Style): string {
  const escaped = text.replace(/[\\()]/g, (char) => `\\${char}`);
  return `BT /${bold ? "F2" : "F1"} ${size} Tf ${color} rg ${x} ${y.toFixed(1)} Td (${escaped}) Tj ET`;
}

/** Flows the report down as many pages as it needs. */
function layOut(title: string, sections: ReportSection[]): string[][] {
  const pages: string[][] = [[]];
  let y = HEIGHT - MARGIN;

  /** Starts a new page when the next block would not fit. */
  const reserve = (height: number) => {
    if (y - height >= MARGIN + 12) return;
    pages.push([]);
    y = HEIGHT - MARGIN;
  };
  const write = (text: string, style: Style, indent = 0) => {
    for (const line of wrap(text, style, TEXT_WIDTH - indent)) {
      const height = style.size * 1.45;
      reserve(height);
      y -= height;
      pages[pages.length - 1].push(drawText(line, MARGIN + indent, y, style));
    }
  };

  write(title, { size: 20, bold: true });
  for (const { level, title: heading, paragraphs, facts, items } of sections) {
    const { space, ...style } = HEADINGS[level];
    // Keeps a heading together with the first lines below it.
    reserve(space + style.size * 1.45 + 34);
    y -= space;
    write(heading, style);
    y -= 3;
    for (const paragraph of paragraphs ?? []) {
      write(paragraph, BODY);
      y -= 3;
    }
    for (const { label, value } of facts ?? []) {
      reserve(BODY.size * 1.45);
      const top = y;
      const page = pages.length;
      write(value, BODY, LABEL_WIDTH);
      pages[page - 1].push(
        drawText(encode(label), MARGIN, top - BODY.size * 1.45, { ...BODY, color: MUTED }),
      );
      y -= 2;
    }
    for (const item of items ?? []) {
      reserve(BODY.size * 1.45);
      pages[pages.length - 1].push(
        drawText(encode("•"), MARGIN + 2, y - BODY.size * 1.45, { ...BODY, color: GREEN }),
      );
      write(item, BODY, 14);
      y -= 2;
    }
  }
  return pages;
}

export function createPdf(title: string, footer: string, sections: ReportSection[]): Blob {
  const pages = layOut(title, sections);
  const firstPage = 5;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    `<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((_, index) => `${firstPage + index * 2} 0 R`).join(" ")}] >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
  ];
  pages.forEach((lines, index) => {
    const small: Style = { size: 8, color: MUTED };
    const number = `Page ${index + 1} of ${pages.length}`;
    const content = [
      ...lines,
      drawText(encode(footer), MARGIN, 32, small),
      drawText(number, WIDTH - MARGIN - measure(number, small), 32, small),
    ].join("\n");
    objects.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${WIDTH} ${HEIGHT}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${firstPage + index * 2 + 1} 0 R >>`,
      `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    );
  });

  // Every character is one byte, so string positions are the byte offsets the file index needs.
  let file = "%PDF-1.4\n%\xe2\xe3\xcf\xd3\n";
  const offsets = objects.map((object, index) => {
    const offset = file.length;
    file += `${index + 1} 0 obj\n${object}\nendobj\n`;
    return offset;
  });
  const index = file.length;
  const entries = offsets.map((offset) => `${String(offset).padStart(10, "0")} 00000 n \n`);
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${entries.join("")}`;
  file += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${index}\n%%EOF\n`;
  return new Blob([Uint8Array.from(file, (char) => char.charCodeAt(0))], {
    type: "application/pdf",
  });
}
