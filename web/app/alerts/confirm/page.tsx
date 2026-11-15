import OptIn from "../opt-in";

export default async function Page({ searchParams }: { searchParams: Promise<{ t?: string }> }) {
  return <OptIn kind="confirm" token={(await searchParams).t ?? ""} />;
}
