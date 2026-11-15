export default function Loading() {
  return (<><div className="skel" style={{ height: 32, width: 180, marginBottom: 24 }} />
    {[0, 1, 2, 3].map(i => <div key={i} className="skel" style={{ height: 44, marginBottom: 8 }} />)}</>);
}
