import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"),
  title: "PolyLingual - Evidence-first support automation",
  description: "A bilingual support agent that shows its sources, confidence, cost, and human handoff decision.",
  openGraph: {
    title: "PolyLingual - An agent that shows its work.",
    description: "Evidence-first, bilingual support automation.",
    images: [{ url: "/og-v2.png", width: 1200, height: 630, alt: "PolyLingual evidence-first support automation" }],
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
