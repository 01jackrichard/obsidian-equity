import { connection } from 'next/server';
import type { Metadata } from 'next';
import './globals.css';
import './dashboard-dark.css';
import './midnight.css';
import './workspace-layout.css';
import './branding.css';

export const metadata: Metadata = {
  title: {
    default: 'OBSIDIAN EQUITY — Precision. Discipline. Automated Execution.',
    template: '%s | Obsidian Equity'
  },
  description: 'Deterministic trading infrastructure. Explicit rules, strict risk controls, and auditable paper execution.',
  icons: {
    icon: [
      { url: '/favicon.ico', sizes: 'any' },
      { url: '/icon.svg', type: 'image/svg+xml' }
    ],
    apple: '/apple-touch-icon.png',
  }
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  await connection();
  return (
    <html lang="en">
      <head>
        <link rel="icon" href="/favicon.ico" sizes="any" />
        <link rel="icon" href="/icon.svg" type="image/svg+xml" />
        <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
        <link rel="preload" href="/fonts/matrix-display.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/matrix-label.ttf" as="font" type="font/ttf" crossOrigin="anonymous" />
      </head>
      <body>{children}</body>
    </html>
  );
}
