import type { Metadata, Viewport } from "next";
import { Anek_Devanagari, Montserrat } from "next/font/google";
import { connection } from "next/server";
import "./globals.css";

const montserrat = Montserrat({ subsets: ["latin"], variable: "--font-montserrat" });
// Only for the Hindi letters, because Montserrat has none.
const hindi = Anek_Devanagari({ subsets: ["devanagari"], variable: "--font-hindi" });

export const metadata: Metadata = {
  title: "DineVoice",
  description: "Tell the restaurant how your food was.",
};

export const viewport: Viewport = {
  themeColor: "#6c5ce7",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Every visit gets its own page. A page made at build time could not have the secret number
  // that src/proxy.ts makes for each visit.
  await connection();
  return (
    <html lang="en" className={`${montserrat.variable} ${hindi.variable}`}>
      <body>{children}</body>
    </html>
  );
}
