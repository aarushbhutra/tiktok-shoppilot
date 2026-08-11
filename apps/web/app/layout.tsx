import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "ShopPilot | Merchant Operations",
  description: "Local transaction-safe merchant operations simulator.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
