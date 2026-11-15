// Dashboard uploads go through a server action, whose default body limit is 1 MB. Keep this a bit above the API's DQM_MAX_UPLOAD_MB (50)
// so the API, not Next, produces the "file too large" message.
// Headers: no framing (clickjacking), no sniffing, and no Referer at all (the /alerts/* email links carry tokens in the URL).
// The CSP allows only this origin; Next's own inline bootstrap scripts and our inline styles need 'unsafe-inline'.
const csp = ["default-src 'self'", "script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
  "connect-src 'self'", "frame-ancestors 'none'", "form-action 'self'", "base-uri 'self'", "object-src 'none'"].join("; ");

export default {
  experimental: { serverActions: { bodySizeLimit: "55mb" } },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "Content-Security-Policy", value: csp }, { key: "X-Frame-Options", value: "DENY" }, { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "no-referrer" }, { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
    ] }];
  },
};
