import { backendUrl } from "@/lib/api";

export default function ReceiptViewer({ requestId, mime, signedUrl }: { requestId: number; mime: string | null; signedUrl: string | null }) {
  const src = signedUrl ?? backendUrl(`/requests/${requestId}/receipt`);
  return (
    <div className="sticky top-4 h-[75vh] overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
      {mime === "application/pdf" ? (
        <iframe src={src} className="h-full w-full" title="Receipt" />
      ) : (
        <a href={src} target="_blank" rel="noreferrer" className="block h-full overflow-auto">
          {/* eslint-disable-next-line @next/next/no-img-element -- signed, private receipt URL */}
          <img src={src} alt="Receipt" className="mx-auto max-w-full" />
        </a>
      )}
    </div>
  );
}
