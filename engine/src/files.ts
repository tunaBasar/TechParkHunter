/** Başvuru ve profil akışlarının ortak dosya yolu: base64 FileSpec -> File, accept denetimi. Yazma: dom.writeFiles. */
export interface FileSpec { kind: "cv" | "cover_letter"; name: string; mime: string; base64: string }

export function specToFile(w: any, spec: FileSpec): File | null {
  try {
    const bin = atob(spec.base64 || "");
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new w.File([bytes], spec.name || (spec.kind === "cv" ? "cv.pdf" : "on_yazi.pdf"), { type: spec.mime || "application/pdf" }) as File;
  } catch { return null; }
}

export function acceptsFile(accept: string, file: File): boolean {
  const toks = (accept || "").split(",").map((x) => x.trim().toLowerCase()).filter(Boolean);
  if (!toks.length) return true;
  const name = file.name.toLowerCase();
  const mime = (file.type || "").toLowerCase();
  return toks.some((t) => t.startsWith(".") ? name.endsWith(t) : t.endsWith("/*") ? mime.startsWith(t.slice(0, -1)) : t === mime);
}
