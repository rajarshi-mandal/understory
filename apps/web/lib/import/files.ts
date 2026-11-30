const PHOTO = /\.(jpe?g|png|heic|heif)$/i;

export const isPhoto = (file: File) => PHOTO.test(file.name) && !file.name.startsWith(".");

function fileOf(entry: FileSystemFileEntry) {
  return new Promise<File>((resolve, reject) => entry.file(resolve, reject));
}

async function readAll(directory: FileSystemDirectoryEntry): Promise<FileSystemEntry[]> {
  const reader = directory.createReader();
  const entries: FileSystemEntry[] = [];
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!batch.length) return entries;
    entries.push(...batch);
  }
}

async function walk(entry: FileSystemEntry, out: PickedFile[]): Promise<void> {
  if (entry.isFile) {
    const file = await fileOf(entry as FileSystemFileEntry);
    if (isPhoto(file)) out.push({ file, path: entry.fullPath.replace(/^\/+/, "") });
  } else if (entry.isDirectory) {
    for (const child of await readAll(entry as FileSystemDirectoryEntry)) await walk(child, out);
  }
}

export interface PickedFile {
  file: File;
  path: string;
}

export interface PickedPhotos {
  files: PickedFile[];
  folder: string | null;
}

export function photosFromDrop(data: DataTransfer): Promise<PickedPhotos> {
  const entries = [...data.items].flatMap((item) => {
    const entry = item.kind === "file" ? item.webkitGetAsEntry?.() : null;
    return entry ? [entry] : [];
  });
  const loose = [...data.files];
  const folders = entries.filter((e) => e.isDirectory);
  return (async () => {
    if (!entries.length) return { files: sortPhotos(loose.filter(isPhoto).map((file) => ({ file, path: file.name }))), folder: null };
    const out: PickedFile[] = [];
    for (const entry of entries) await walk(entry, out);
    return { files: sortPhotos(out), folder: folders.length === 1 ? folders[0].name : null };
  })();
}

export function photosFromInput(list: FileList | null): PickedPhotos {
  const files = [...(list ?? [])].filter(isPhoto).map((file) => {
    const relative = (file as File & { webkitRelativePath?: string }).webkitRelativePath;
    return { file, path: relative || file.name };
  });
  const folder = files[0]?.path.includes("/") ? files[0].path.split("/")[0] : null;
  return { files: sortPhotos(files), folder };
}

export function sortPhotos(files: PickedFile[]): PickedFile[] {
  return [...files].sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true }));
}

export function nameFor({ files, folder }: PickedPhotos): string {
  if (folder) return folder;
  const when = new Date(Math.min(...files.map((f) => f.file.lastModified)));
  return `Photos · ${when.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
}
