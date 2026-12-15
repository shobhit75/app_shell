import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "TripSphere | Find your next stay",
  description: "A travel reservation experience running on the shared app_shell platform."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
