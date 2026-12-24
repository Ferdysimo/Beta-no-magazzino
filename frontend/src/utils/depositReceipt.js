// Lettura degli scontrini di versamento della banca.
// Conta soltanto la voce "TOTALE IMPORTO (EURO)": l'importo e tutto a destra,
// sulla stessa riga. La riga si legge nella foto intera e poi da vicino, con e
// senza ombre: l'importo e certo solo se le letture vanno d'accordo.
// Una foto puo contenere piu scontrini: vale la loro somma.

// Lo sportello accetta soltanto banconote: i centesimi sono sempre zero e non
// si leggono, e l'importo e un multiplo di 5.
const AMOUNT = /(?<![\d.,])(\d{1,3}(?:\s?\.\s?\d{3})+|\d{1,6})\s?,\s?[\dOo]{2}(?!\d)/;
const DATE = /(?<!\d)(\d{2})\/(\d{2})\/(20\d{2})(?!\d)/;
// La voce "TOTALE IMPORTO (EURO)" si riconosce anche se una lettera e sbagliata:
// basta IMPORTO oppure (EURO), che tra parentesi compare soltanto qui. Il numero
// dice quante lettere ci sono tra l'inizio della voce e quella parola.
const TITLE_WORDS = [[/^.{0,2}MPORT/i, 7], [/^[({]E.{0,3}O/i, 15]];
// Ogni scontrino riporta queste voci una sola volta.
const ONCE_PER_RECEIPT = [/^SPO$/i, /^VERSATO$/i, /^IBAN$/i, /^CONTANTI/i];

const middle = (word) => (word.bbox.y0 + word.bbox.y1) / 2;

const readDate = (text) => {
  const match = text.match(DATE);
  if (!match) return null;
  const iso = `${match[3]}-${match[2]}-${match[1]}`;
  const parsed = new Date(`${iso}T12:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === iso ? iso : null;
};

// `lines`: righe del lettore, ognuna un elenco di parole { text, bbox }.
export const parseReceipts = (lines) => {
  const totals = [];
  const counts = ONCE_PER_RECEIPT.map(() => 0);
  let date = null;

  lines.forEach(words => {
    let text = '';
    words.forEach(word => {
      text += `${word.text} `;
      ONCE_PER_RECEIPT.forEach((pattern, index) => {
        if (pattern.test(word.text)) counts[index] += 1;
      });
    });
    date = date || readDate(text);

    let titleEnd = -Infinity;
    words.forEach((word, index) => {
      const title = TITLE_WORDS.find(([pattern]) => pattern.test(word.text));
      if (!title || word.bbox.x0 < titleEnd) return;
      const letter = (word.bbox.x1 - word.bbox.x0) / word.text.length;
      const start = word.bbox.x0 - title[1] * letter;
      titleEnd = start + 23 * letter;
      const next = words.findIndex((other, position) => (
        position > index && (/NOTE$|^TOTAL/i.test(other.text) || other.bbox.x0 > start + 48 * letter)
      ));
      const match = words.slice(index + 1, next < 0 ? undefined : next)
        .map(other => other.text).join(' ').match(AMOUNT);
      const value = match ? Number(match[1].replace(/[\s.]/g, '')) : 0;
      totals.push({
        x: start,
        y: middle(word),
        letter,
        amount: value > 0 && value % 5 === 0 ? value : null,
      });
    });
  });

  return {
    date,
    expected: Math.max(...counts, totals.length),
    receipts: totals,
  };
};

const draw = (bitmap, angle, scale, area) => {
  const sideways = Math.abs(Math.sin(angle)) > 0.7;
  const width = sideways ? bitmap.height : bitmap.width;
  const height = sideways ? bitmap.width : bitmap.height;
  const box = area || { x: 0, y: 0, width, height };
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(box.width * scale);
  canvas.height = Math.round(box.height * scale);
  const context = canvas.getContext('2d', { willReadFrequently: true });
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.scale(scale, scale);
  context.translate(width / 2 - box.x, height / 2 - box.y);
  context.rotate(angle);
  context.drawImage(bitmap, -bitmap.width / 2, -bitmap.height / 2);
  return canvas;
};

// Toglie ombre e colore della carta: ogni punto si confronta con la luminosita
// media dell'area intorno, cosi resta soltanto l'inchiostro.
const flattenLight = (canvas, radius) => {
  const { width, height } = canvas;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  const image = context.getImageData(0, 0, width, height);
  const { data } = image;
  const gray = new Float32Array(width * height);
  const sums = new Float64Array((width + 1) * (height + 1));
  for (let y = 0; y < height; y += 1) {
    let row = 0;
    for (let x = 0; x < width; x += 1) {
      const index = y * width + x;
      const value = 0.299 * data[index * 4] + 0.587 * data[index * 4 + 1] + 0.114 * data[index * 4 + 2];
      gray[index] = value;
      row += value;
      sums[(y + 1) * (width + 1) + x + 1] = sums[y * (width + 1) + x + 1] + row;
    }
  }
  for (let y = 0; y < height; y += 1) {
    const top = Math.max(0, y - radius);
    const bottom = Math.min(height, y + radius + 1);
    for (let x = 0; x < width; x += 1) {
      const left = Math.max(0, x - radius);
      const right = Math.min(width, x + radius + 1);
      const total = sums[bottom * (width + 1) + right] - sums[top * (width + 1) + right]
        - sums[bottom * (width + 1) + left] + sums[top * (width + 1) + left];
      const mean = total / ((bottom - top) * (right - left));
      const index = y * width + x;
      const value = Math.max(0, Math.min(255, 255 - (mean * 0.92 - gray[index]) * 5));
      data[index * 4] = value;
      data[index * 4 + 1] = value;
      data[index * 4 + 2] = value;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
};

// Riletture da vicino: larghezza di una lettera in pixel, con o senza ombre.
// Le due versioni sbagliano in modo diverso (per esempio 5 letto come 9).
const CLOSE_UPS = [{ size: 20, flatten: true }, { size: 26, flatten: false }];
const TIE_BREAK = { size: 32, flatten: false };

// Certo con due letture uguali e nessuna diversa, oppure con tre uguali su quattro.
export const agreeOnAmount = (readings) => {
  const amounts = readings.filter(amount => amount !== null);
  const times = (amount) => amounts.filter(other => other === amount).length;
  const [amount = null] = [...amounts].sort((a, b) => times(b) - times(a));
  const same = times(amount);
  return { amount, certain: same > 1 && (same === amounts.length || same > 2) };
};

// Rilegge da vicino la riga di un solo scontrino, partendo dalla sua posizione.
const readClosely = async (bitmap, angle, total, recognize) => {
  const { letter } = total;
  const area = {
    x: total.x - 3 * letter, y: total.y - 9 * letter, width: 52 * letter, height: 18 * letter,
  };
  const readings = [total.amount];
  const look = async ({ size, flatten }) => {
    const canvas = draw(bitmap, angle, Math.min(5, size / letter), area);
    const { lines } = await recognize(flatten ? flattenLight(canvas, size * 2) : canvas);
    const distance = (found) => Math.hypot(found.x - 3 * size, found.y - 9 * size);
    const [found] = parseReceipts(lines).receipts.sort((a, b) => distance(a) - distance(b));
    readings.push(found ? found.amount : null);
  };
  for (const closeUp of CLOSE_UPS) await look(closeUp);
  if (!agreeOnAmount(readings).certain) await look(TIE_BREAK);
  return agreeOnAmount(readings);
};

// `recognize(canvas)` restituisce { lines, angle }: le righe e la piccola
// inclinazione che il lettore ha corretto da solo.
export const readDepositPhoto = async (blob, recognize) => {
  const bitmap = await createImageBitmap(blob);
  const turns = bitmap.width > bitmap.height ? [1, 3, 0, 2] : [0, 1, 3, 2];
  let result = { amount: null, certain: false, receipts: 0, date: null };
  try {
    for (const flatten of [false, true]) {
      for (const turn of turns) {
        const base = (turn * Math.PI) / 2;
        const canvas = draw(bitmap, base, 1);
        const { lines, angle } = await recognize(flatten ? flattenLight(canvas, 30) : canvas);
        const page = parseReceipts(lines);
        if (page.receipts.length) {
          const found = [];
          for (const total of page.receipts) {
            found.push(await readClosely(bitmap, base + angle, total, recognize));
          }
          const complete = found.every(item => item.amount !== null);
          result = {
            amount: complete ? found.reduce((sum, item) => sum + item.amount, 0) : null,
            // Certo solo se ogni scontrino visto nella foto e stato letto e confermato.
            certain: found.length >= page.expected && found.every(item => item.certain),
            receipts: page.expected,
            date: page.date || result.date,
          };
          break;
        }
      }
      if (result.amount !== null) return result;
    }
    return result;
  } finally {
    bitmap.close?.();
  }
};

// Collega il lettore: restituisce le righe con la posizione di ogni parola.
export const recognizeWith = (worker) => async (canvas) => {
  const { data } = await worker.recognize(canvas, { rotateAuto: true }, { text: false, blocks: true });
  return {
    angle: data.rotateRadians || 0,
    lines: (data.blocks || []).flatMap(block => (
      block.paragraphs.flatMap(paragraph => paragraph.lines.map(line => line.words))
    )),
  };
};
