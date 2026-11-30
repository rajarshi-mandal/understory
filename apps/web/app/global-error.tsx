"use client";

import { useEffect } from "react";
import { ErrorScreen } from "@/components/site/ErrorScreen";
import { themeInitScript } from "@/lib/theme/script";
import { fontVariables } from "./fonts";
import "./globals.css";

export default function GlobalError({ error }: { error: Error & { digest?: string } }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning className={fontVariables}>
      <head>
        <title>Understory</title>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body>
        <ErrorScreen />
      </body>
    </html>
  );
}
