import { SiteFooter } from "@/components/site/SiteFooter";
import { SiteHeader } from "@/components/site/SiteHeader";

export default function SiteLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="grain">
      <SiteHeader variant="editorial" />
      {children}
      <SiteFooter />
    </div>
  );
}
