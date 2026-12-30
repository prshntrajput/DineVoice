import type { Metadata, Viewport } from "next";
import { Anek_Devanagari } from "next/font/google";
import { connection } from "next/server";
import "./globals.css";

// One family for both scripts, so Hindi and English look like equals.
const anek = Anek_Devanagari({
  subsets: ["devanagari", "latin"],
  axes: ["wdth"],
  variable: "--font-anek",
});

export const metadata: Metadata = {
  title: "DineVoice",
  description: "Tell the restaurant how your food was.",
};

export const viewport: Viewport = {
  themeColor: "#0f5b3c",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Every visit gets its own page. A page made at build time could not have the secret number
  // that src/proxy.ts makes for each visit.
  await connection();
  return (
    <html lang="en" className={anek.variable}>
      <body>{children}</body>
    </html>
  );
}
