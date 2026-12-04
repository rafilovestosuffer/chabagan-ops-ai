import type { Metadata } from "next";
import { Toaster } from "@/components/ui/sonner";
import { Translator } from "@/components/language";
import "./globals.css";

// Fonts are self-hosted from public/fonts (General Sans for text, Commit Mono for IDs and numbers);
// the @font-face rules are in globals.css.

export const metadata: Metadata = {
  title: "CHA-BAGAN OPS AI",
  description: "Agentic incident commander for a service mesh",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="dark h-full antialiased"
    >
      <body className="min-h-full flex flex-col">
        {children}
        <Translator />
        <Toaster position="top-right" richColors theme="dark" closeButton />
      </body>
    </html>
  );
}
