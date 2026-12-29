/** One word, or the space between two words. */
export type Token = { text: string; start: number; isWord: boolean };

/** Two places in the list of tokens. The manager can also tap the last word first. */
export type Range = { first: number; last: number };

const LETTER_OR_NUMBER = /[\p{L}\p{M}\p{N}]/u;
const SIGNS_AT_THE_ENDS = /^[^\p{L}\p{M}\p{N}]+|[^\p{L}\p{M}\p{N}]+$/gu;

export function cutIntoTokens(transcript: string): Token[] {
  return Array.from(transcript.matchAll(/\s+|\S+/g), (found) => ({
    text: found[0],
    start: found.index,
    isWord: LETTER_OR_NUMBER.test(found[0]),
  }));
}

export function isInside(place: number, { first, last }: Range): boolean {
  return Math.min(first, last) <= place && place <= Math.max(first, last);
}

/** The customer's own words, copied out of the transcript. Nobody can type a quote. */
export function quoteFrom(transcript: string, tokens: Token[], range: Range): string {
  const start = tokens[Math.min(range.first, range.last)];
  const end = tokens[Math.max(range.first, range.last)];
  return transcript.slice(start.start, end.start + end.text.length).replace(SIGNS_AT_THE_ENDS, "");
}

/** The dashboard counts topics, so they are all in English. Our API checks this again. */
export function isEnglish(text: string): boolean {
  return !/\p{L}/u.test(text.replace(/\p{Script=Latin}/gu, ""));
}
