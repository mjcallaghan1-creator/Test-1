import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Dean's Swing Coach",
  description: "Upload your swing. Get coached on it. Modeled on Alex Bregman.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
