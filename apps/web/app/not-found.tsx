import Link from "next/link";
import { LogoMark } from "@/components/site/Logo";

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center px-6">
      <div className="max-w-3xl text-center">
        <LogoMark className="mx-auto size-10" />
        <p className="eyebrow mt-8 text-[0.8125rem]">Off trail</p>
        <h1 className="font-display mt-4 text-[clamp(1.5rem,7.8vw,3.6rem)] leading-[0.95] tracking-[-0.035em] whitespace-nowrap">
          This path isn’t mapped.
        </h1>
        <p className="mt-5 text-fg-muted">The page you’re looking for doesn’t exist, or it moved.</p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/" className="inline-flex h-11 items-center rounded-full bg-fg px-5 text-[0.9rem] font-medium whitespace-nowrap text-bg">
            Back to the story
          </Link>
          <Link href="/explore" className="inline-flex h-11 items-center rounded-full border border-hairline-strong px-5 text-[0.9rem] whitespace-nowrap">
            Explore the woods
          </Link>
        </div>
      </div>
    </main>
  );
}
