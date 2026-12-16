/** Client-side mirror of api/tools/uploads.py. It only gives fast feedback; the server re-validates everything. */
export const MAX_FILES = 3;
export const MAX_FILE_BYTES = 3 * 1024 * 1024;
export const MAX_TOTAL_BYTES = 4 * 1024 * 1024;
export const ACCEPT = ".png,.jpg,.jpeg,.pdf,image/png,image/jpeg,application/pdf";
const TYPES = ["image/png", "image/jpeg", "application/pdf"];

export interface FileInfo { name: string; size: number; type: string }

export function checkFiles(files: FileInfo[]): string[] {
  const errs: string[] = [];
  if (files.length === 0) errs.push("Attach at least one document.");
  if (files.length > MAX_FILES) errs.push(`At most ${MAX_FILES} files per run.`);
  for (const f of files) {
    if (!TYPES.includes(f.type)) errs.push(`${f.name}: only PNG, JPEG and PDF files are accepted.`);
    if (f.size > MAX_FILE_BYTES) errs.push(`${f.name}: larger than 3 MB.`);
    if (f.size === 0) errs.push(`${f.name}: the file is empty.`);
  }
  if (files.reduce((a, f) => a + f.size, 0) > MAX_TOTAL_BYTES) errs.push("Files are too large together (4 MB total).");
  return errs;
}
