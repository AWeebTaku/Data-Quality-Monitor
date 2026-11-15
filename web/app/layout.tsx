import "./g.css";
import { Geist, Geist_Mono } from "next/font/google";
import { cookies } from "next/headers";
import { logout } from "./auth";

const geist = Geist({ subsets: ["latin"], variable: "--font-geist" });
const mono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono" });
export const metadata = { title: "Data Quality Monitor" };

export default async function Root({ children }: { children: React.ReactNode }) {
  const signedIn = (await cookies()).has("dqm_key");
  return (
    <html lang="en" className={`${geist.variable} ${mono.variable}`}>
      <body>
        <header className="top">
          <a className="brand" href="/">Data Quality Monitor</a>
          {signedIn && <form action={logout}><button className="link">Sign out</button></form>}
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
