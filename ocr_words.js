// OCR offsets in Python and the scanner are Unicode code points. Intl.Segmenter
// reports UTF-16 offsets, so count code points as we walk its segments.
const ocrSegmenters = new Map();
function ocrWordRanges(text) {
  if (!text) return [];
  const language = /\p{Script=Hangul}/u.test(text) ? 'ko' : 'ja';
  if (typeof Intl.Segmenter !== 'function') {
    // Older runtimes without a dictionary word breaker can still skip punctuation.
    return Array.from(text.matchAll(/[\p{L}\p{M}\p{N}]+/gu), match => {
      const start = Array.from(text.slice(0, match.index)).length;
      return [start, start + Array.from(match[0]).length];
    });
  }
  if (!ocrSegmenters.has(language)) {
    ocrSegmenters.set(language, new Intl.Segmenter(language, {granularity:'word'}));
  }
  let offset = 0;
  const ranges = [];
  for (const {segment, isWordLike} of ocrSegmenters.get(language).segment(text)) {
    const end = offset + Array.from(segment).length;
    if (isWordLike) ranges.push([offset, end]);
    offset = end;
  }
  return ranges;
}

if (typeof module !== 'undefined') module.exports = ocrWordRanges;
