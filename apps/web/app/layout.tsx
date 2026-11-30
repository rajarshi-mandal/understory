import type { Metadata, Viewport } from "next";
import { MotionProvider } from "@/components/site/MotionProvider";
import { themeInitScript } from "@/lib/theme/script";
import { fontVariables } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: process.env.NEXT_PUBLIC_SITE_URL ? new URL(process.env.NEXT_PUBLIC_SITE_URL) : undefined,
  title: { default: "Understory", template: "%s" },
  description:
    "Understory identifies invasive plants and spotted-lanternfly life stages with a statistical safety guarantee, forecasts their spread, and plans the volunteer workday that prevents the most of it.",
  applicationName: "Understory",
  authors: [{ name: "Rajarshi Mandal" }],
  openGraph: { type: "website", siteName: "Understory", locale: "en_US" },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f1ea" },
    { media: "(prefers-color-scheme: dark)", color: "#0b1410" },
  ],
  colorScheme: "light dark",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      data-theme="light"
      suppressHydrationWarning
      className={fontVariables}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body>
        <MotionProvider>{children}</MotionProvider>
      </body>
    </html>
  );
}
