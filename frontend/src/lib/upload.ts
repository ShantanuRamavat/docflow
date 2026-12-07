// Vercel (4.5 MB) and Lambda (6 MB) cap request bodies, so photos are shrunk in the browser before upload.
// 2000 px on the long side is plenty for reading a receipt and also keeps model costs down.
export const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;
const MAX_SIDE = 2000;

export async function prepareReceipt(file: File): Promise<File> {
  const shrinkable = ["image/jpeg", "image/png", "image/webp"].includes(file.type);
  if (!shrinkable) {
    if (file.size > MAX_UPLOAD_BYTES) {
      throw new Error(file.type === "application/pdf"
        ? "That PDF is over 4 MB. Export a smaller PDF or upload a photo instead."
        : "That file is over 4 MB. Upload a JPEG or PNG photo instead.");
    }
    return file;
  }
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size <= 1.5 * 1024 * 1024) {
    bitmap.close();
    return file;
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return file;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  for (const quality of [0.85, 0.7, 0.55]) {
    const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, "image/jpeg", quality));
    if (blob && blob.size <= MAX_UPLOAD_BYTES) {
      return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
    }
  }
  throw new Error("Couldn't shrink that photo under 4 MB. Try a closer, smaller photo.");
}
