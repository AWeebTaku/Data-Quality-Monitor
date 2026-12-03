import "./g.css";
import localFont from "next/font/local";
import { cookies } from "next/headers";
import { logout } from "./auth";

// Bundled (no network at build time), same files the desktop app uses.
const geist = localFont({ src: "./fonts/Geist-Variable.woff2", variable: "--font-geist", weight: "100 900", display: "swap" });
const mono = localFont({ src: "./fonts/GeistMono-Variable.woff2", variable: "--font-geist-mono", weight: "100 900", display: "swap" });
export const metadata = { title: "Data Quality Monitor" };

export default async function Root({ children }: { children: React.ReactNode }) {
  const signedIn = (await cookies()).has("dqm_key");
  return (
    <html lang="en" className={`${geist.variable} ${mono.variable}`}>
      <body>
        <header className="top">
          <a className="brand" href="/"><img src="/mark.svg" alt="" width={26} height={26} />Data Quality Monitor</a>
          {signedIn && <form action={logout}><button className="link">Sign out</button></form>}
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
