"use client";

import { useEffect } from "react";
import { ErrorScreen } from "@/components/site/ErrorScreen";

export default function Error({ error }: { error: Error & { digest?: string } }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return <ErrorScreen />;
}
