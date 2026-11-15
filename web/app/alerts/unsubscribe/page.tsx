import OptIn from "../opt-in";

export default async function Page({ searchParams }: { searchParams: Promise<{ t?: string }> }) {
  return <OptIn kind="unsubscribe" token={(await searchParams).t ?? ""} />;
}
