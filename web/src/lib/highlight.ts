// Highlight a cited passage in the PDF text layer.
//
// react-pdf renders the page's text as items (usually one per line), and a quote can start
// and end in the middle of lines. So we join every item's text, find the quote in that
// (ignoring case and spacing), and map the match back to a character range inside each
// item it touches. One pass over the page text: O(page length + quote length).

export type Ranges = Map<number, [start: number, end: number]>; // item index -> [start, end)

export function normalise(text: string): string {
  return text.replace(/\s+/g, " ").trim().toLowerCase();
}

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function findHighlightRanges(items: string[], quote: string): Ranges {
  const target = normalise(quote);
  const ranges: Ranges = new Map();
  if (target.length < 4) return ranges; // too short to point at anything meaningful

  // Normalised page text, plus where each of its characters came from.
  let text = "";
  const origin: [item: number, char: number][] = [];
  items.forEach((str, item) => {
    for (let char = 0; char < str.length; char++) {
      const c = str[char] ?? "";
      if (/\s/.test(c)) {
        if (text.length > 0 && !text.endsWith(" ")) {
          text += " ";
          origin.push([item, char]);
        }
      } else {
        text += c.toLowerCase();
        origin.push([item, char]);
      }
    }
    // Items are separate runs of text: treat the gap between them as a space.
    if (text.length > 0 && !text.endsWith(" ")) {
      text += " ";
      origin.push([item, -1]);
    }
  });

  const at = text.indexOf(target);
  if (at === -1) return ranges;
  for (let k = at; k < at + target.length; k++) {
    const [item, char] = origin[k] ?? [-1, -1];
    if (char < 0) continue; // the gap between items
    const range = ranges.get(item);
    ranges.set(item, range ? [range[0], char + 1] : [char, char + 1]);
  }
  return ranges;
}

/** HTML for one text item, with its highlighted range (if any) wrapped in <mark>. */
export function renderItem(str: string, range: [number, number] | undefined): string {
  if (!range) return escapeHtml(str);
  const [start, end] = range;
  return (
    escapeHtml(str.slice(0, start)) +
    `<mark class="pdf-highlight">${escapeHtml(str.slice(start, end))}</mark>` +
    escapeHtml(str.slice(end))
  );
}
