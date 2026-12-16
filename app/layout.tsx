import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Libre_Caslon_Text } from "next/font/google";
import Link from "next/link";
import { Footer } from "@/components/Footer";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });
const mono = JetBrains_Mono({ variable: "--font-jetbrains", subsets: ["latin"] });
const caslon = Libre_Caslon_Text({ variable: "--font-caslon", subsets: ["latin"], weight: "400" });

export const metadata: Metadata = {
  title: "ClaimPilot",
  description: "Multi-agent orchestration for general-insurance operations, with a human decision.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={`${inter.variable} ${mono.variable} ${caslon.variable} flex min-h-screen flex-col antialiased`}>
        <nav aria-label="Site" className="flex items-center justify-between border-b border-rule px-4 py-2 text-sm sm:px-8">
          <Link href="/" className="font-semibold">ClaimPilot</Link>
          <span className="flex gap-5"><Link href="/review" className="hover:underline">Review inbox</Link><Link href="/observability" className="hover:underline">Observability</Link></span>
        </nav>
        <main className="flex-1">{children}</main>
        <Footer />
      </body>
    </html>
  );
}
