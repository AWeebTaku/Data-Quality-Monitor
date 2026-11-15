"use client";
export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (<div className="empty"><h1>Could not load this page</h1>
    <p>The service did not answer, or answered with an error. Your data is unaffected. Try again, and if it keeps happening check that the API is running.</p>
    <button className="primary" onClick={reset}>Try again</button></div>);
}
