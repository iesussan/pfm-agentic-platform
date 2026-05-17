/**
 * Factories de fixtures dinámicos — qa-e2e@v0.1.0 T2.5.
 */

function minimalValidPdfBytes(extraPaddingBytes = 0): Buffer {
  const body = [
    '%PDF-1.4',
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Count 0 /Kids [] >> endobj',
    'xref',
    '0 3',
    '0000000000 65535 f ',
    '0000000009 00000 n ',
    '0000000057 00000 n ',
    'trailer << /Size 3 /Root 1 0 R >>',
    'startxref',
    '107',
    '%%EOF',
  ].join('\n');
  const padding = extraPaddingBytes > 0 ? Buffer.alloc(extraPaddingBytes, 0x20) : Buffer.alloc(0);
  return Buffer.concat([Buffer.from(body, 'utf-8'), padding]);
}

export function makeNonPdf(): { name: string; mimeType: string; buffer: Buffer } {
  return {
    name: 'not-a-pdf.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('this is not a pdf, just a text file\n', 'utf-8'),
  };
}

export function makeInvalidMagicPdf(): { name: string; mimeType: string; buffer: Buffer } {
  return {
    name: 'fake.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('NOT-PDF\nsome content but no magic bytes\n', 'utf-8'),
  };
}

export function makeLargePdf(sizeMb: number = 11): { name: string; mimeType: string; buffer: Buffer } {
  const paddingBytes = sizeMb * 1024 * 1024;
  return {
    name: `large-${sizeMb}mb.pdf`,
    mimeType: 'application/pdf',
    buffer: minimalValidPdfBytes(paddingBytes),
  };
}

export function makeAlteredPdf(seed: number): { name: string; mimeType: string; buffer: Buffer } {
  const base = minimalValidPdfBytes(0);
  const buf = Buffer.from(base);
  buf.writeUInt8(seed % 256, buf.length - 1);
  return {
    name: `altered-${seed}.pdf`,
    mimeType: 'application/pdf',
    buffer: buf,
  };
}
