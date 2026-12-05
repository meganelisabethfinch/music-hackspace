import { ARTISTS } from "./jam";

export const PHOTO_BASE = "/static/start/img";
export const PHOTO_SIZE = 360; // every photo is a 360x360 webp

// "B.B. King" -> "b-b-king", "D'Angelo" -> "d-angelo"
export const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

// Every curated artist has a photo. Artists picked from the full list do not (they get a text pad).
export function artistPhoto(name: string): string | null {
  return ARTISTS[name] ? `${PHOTO_BASE}/${slug(name)}.webp` : null;
}

// Genres that have a photo in public/static/start/img (genre-<slug>.webp).
export const GENRES_WITH_PHOTO = [
  "Bossa Nova", "Rock", "Progressive Rock", "Latin", "Jazz", "Blues", "Funk", "Neo-soul", "Pop", "Reggae",
  "Hip hop", "Electronic", "Soul", "Metal",
];
export function genrePhoto(name: string): string | null {
  return GENRES_WITH_PHOTO.includes(name) ? `${PHOTO_BASE}/genre-${slug(name)}.webp` : null;
}
