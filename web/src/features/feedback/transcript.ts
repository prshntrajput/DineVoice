import type { Point } from "./api";

export type Piece = { text: string; pointIds: string[] };

/**
 * Cuts the transcript where a quote starts or ends. Quotes can overlap, so one piece can belong
 * to more than one point.
 */
export function cutIntoPieces(transcript: string, points: Point[]): Piece[] {
  // Our API counts whole characters. JavaScript counts an emoji as two, but not in this array.
  const characters = Array.from(transcript);
  const quotes = points.flatMap(({ id, place }) =>
    place ? [{ id, start: place[0], end: place[1] }] : [],
  );
  const cuts = new Set([0, characters.length, ...quotes.flatMap(({ start, end }) => [start, end])]);
  const places = [...cuts].sort((a, b) => a - b);
  return places.slice(1).map((end, before) => {
    const start = places[before];
    return {
      text: characters.slice(start, end).join(""),
      pointIds: quotes.filter((q) => q.start <= start && end <= q.end).map((q) => q.id),
    };
  });
}
