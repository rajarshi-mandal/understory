import { SiteHeader } from "@/components/site/SiteHeader";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="relative h-dvh overflow-hidden bg-bg">
      <SiteHeader variant="app" />
      {children}
    </div>
  );
}
