// What browsers report when a lazily loaded chunk cannot be fetched, typically a tab left open across a deploy
// (the old file names are gone): Chromium, Firefox, Safari and webpack-style loaders respectively.
const CHUNK_LOAD_PATTERN =
  /dynamically imported module|importing a module script failed|loading (css )?chunk [\w-]+ failed/i;

export function isChunkLoadError(error: unknown): boolean {
  return error instanceof Error && CHUNK_LOAD_PATTERN.test(error.message);
}
